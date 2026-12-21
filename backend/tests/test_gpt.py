"""Ejercita el SDK real sin enviar datos ni consumir cuota."""
import json

import httpx
import openai
import pytest
from fastapi.testclient import TestClient

from agentes.asistente import HERRAMIENTAS
from agentes.errores import FalloAgente
from agentes.gpt import ClienteGPT, MODELO
from agentes.modelos import cliente_modelo
from agentes.orquestador import Orquestador
from agentes.roles import AnalisisLLM
from plataforma import app as api
from tests.falsos import guion_ok


def simulado(responder, registro=None):
    def transporte(request):
        assert request.url.path == "/v1/responses"
        datos = json.loads(request.content)
        assert datos["store"] is False and datos["model"] == MODELO
        salida = responder(datos)
        if isinstance(salida, int):
            return httpx.Response(salida, json={"error": {"message": "Fallo de prueba"}})
        cuerpo = dict(id="resp_test", object="response", status="completed", model=MODELO+"-2026-03-17",
                      usage=dict(input_tokens=1000, input_tokens_details=dict(cached_tokens=200),
                                 output_tokens=100, total_tokens=1100))
        return httpx.Response(200, json={**cuerpo, **salida})
    cliente = openai.OpenAI(api_key="prueba", base_url="https://api.openai.com/v1", max_retries=0,
                           http_client=httpx.Client(transport=httpx.MockTransport(transporte)))
    return ClienteGPT(cliente, registro)


def mensaje(texto):
    return {"output": [{"type": "message", "role": "assistant", "content": [
        {"type": "output_text", "text": texto, "annotations": []}]}]}


def test_gpt_investiga_y_espera_aprobacion(monkeypatch):
    guion = guion_ok()
    def responder(datos):
        formato = datos["text"]["format"]
        assert formato["strict"] and not formato["schema"]["additionalProperties"]
        assert "default" not in json.dumps(formato["schema"])
        return mensaje(json.dumps(guion[formato["name"]].pop()))
    a = api.almacen
    gpt = simulado(responder, a.registrar_uso_ia)
    orq = Orquestador(gpt, a, lambda alerta, escenario: [a.consultas[q] for q in ("Q-0001","Q-0002","Q-0003")])
    monkeypatch.setattr(api, "orquestador", orq)
    c = TestClient(api.app)
    assert c.post("/alertas/A-0001/analizar").status_code == 202
    assert orq.en_pausa("A-0001") and not a.sandbox
    p = a.paquetes["A-0001"]
    assert p.trazas.modelos == [MODELO+"-2026-03-17"]
    assert p.trazas.tokens == 3300 and p.trazas.costo_usd == pytest.approx(0.003195)
    consumo = c.get("/consumo-ia").json()
    assert consumo["llamadas"] == 3 and consumo["proveedores"][-1]["proveedor"] == "openai"
    assert c.post("/alertas/A-0001/decision", json=dict(decision="aprobar", usuario="cfo", rol="gerencia",
                  accion_id="pedidos_solo_contado", version_paquete=1)).status_code == 200
    assert len(a.sandbox) == 1 and a.bitacora_integra()


@pytest.mark.parametrize("respuesta,codigo", [
    (429, "modelo_no_disponible"), (mensaje("{}"), "respuesta_invalida"),
    ({"output": [], "status": "incomplete"}, "respuesta_invalida"),
    ({"output": [{"type": "message", "content": [{"type": "refusal", "refusal": "No"}]}]}, "rechazo_del_modelo"),
])
def test_gpt_falla_sin_inventar(respuesta, codigo):
    eventos = []
    with pytest.raises(FalloAgente) as exc:
        simulado(lambda _: respuesta, eventos.append).estructurado(
            modelo="analisis", sistema="Reglas", mensajes=[], esquema=AnalisisLLM)
    assert exc.value.codigo == codigo
    assert len(eventos) == (0 if respuesta == 429 else 1)


def test_consulta_acotada_y_respuesta_final():
    historial = [{"role": "user", "content": "¿Qué alertas existen?"}]
    def responder(datos):
        if datos["tool_choice"] == "auto":
            return {"output": [dict(type="function_call", call_id="call_A", name="resumen_alertas", arguments="{}")]}
        assert datos["input"][-1] == dict(type="function_call_output", call_id="call_A", output="sin alertas")
        return mensaje("Sin alertas.")
    gpt = simulado(responder)
    args = dict(modelo="chat", sistema="Reglas", mensajes=historial, herramientas=HERRAMIENTAS)
    r = gpt.con_herramientas(**args)
    assert r.stop_reason == "tool_use" and r.content[0].name == "resumen_alertas"
    historial.append(dict(role="assistant", content=r.content))
    historial.append(dict(role="user", content=[dict(type="tool_result", tool_use_id="call_A", content="sin alertas")]))
    assert gpt.con_herramientas(**args, usar_herramientas=False).content[0].text == "Sin alertas."
    with pytest.raises(FalloAgente):
        simulado(lambda _: {"output": [dict(type="function_call", name="aprobar", arguments="{}")]}).con_herramientas(**args)


def test_sin_clave_no_cambia_de_proveedor(monkeypatch):
    monkeypatch.setenv("CENTINELA_IA", "openai")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "falsa")
    assert cliente_modelo() is None
    monkeypatch.setenv("OPENAI_API_KEY", "falsa")
    assert isinstance(cliente_modelo(), ClienteGPT)


def test_precios_respeta_proveedor_y_registra_uso(monkeypatch):
    from precios import agentes
    monkeypatch.setenv("CENTINELA_IA", "openai")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ignorada")
    uso = agentes.Uso()
    assert agentes.llamar("prueba", {}, agentes.TOOL_ESTRATEGA, uso) is None
    assert uso.modelos == []
    estrategia = dict(resumen="Comprobar precio", orden_alternativas=["revisar"],
                      estratega_accion_id="revisar", riesgos_y_supuestos=[], alertas_seguridad=[])
    cliente = simulado(lambda datos: mensaje(json.dumps(estrategia)), uso.registrar)
    monkeypatch.setattr(agentes, "cliente_modelo", lambda registro: cliente.con_registro(registro))
    assert agentes.llamar("prueba", {}, agentes.TOOL_ESTRATEGA, uso) == estrategia
    assert uso.modelos == [MODELO+"-2026-03-17"]
    assert uso.costo_usd == pytest.approx(0.001065)
