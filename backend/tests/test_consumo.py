from types import SimpleNamespace
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from agentes.errores import FalloAgente
from agentes.jev import ClienteJev
from agentes.modelos import ClaudeAnthropic, MODELO_RAPIDO
from plataforma.almacen import Almacen
from plataforma.consumo import resumir
from plataforma import app as api


class Texto(BaseModel):
    texto: str


def test_claude_cuenta_respuesta_rechazada_y_modelo_real():
    almacen = Almacen(ejemplos=False)
    respuesta = SimpleNamespace(model=MODELO_RAPIDO, usage=SimpleNamespace(input_tokens=1000, output_tokens=100),
        stop_reason='refusal', stop_details=None, parsed_output=None)
    cliente = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=lambda **_: respuesta)))
    claude = ClaudeAnthropic(cliente=cliente, registrar_uso=almacen.registrar_uso_ia)
    with pytest.raises(FalloAgente):
        claude.estructurado(modelo=MODELO_RAPIDO, sistema='s', mensajes=[], esquema=Texto)
    resumen = resumir(almacen.bitacora, persistente=False)
    assert resumen.llamadas == 1 and resumen.tokens == 1100
    assert resumen.costo_usd == pytest.approx(.0015)
    assert resumen.proveedores[0].modelos[0].modelo == MODELO_RAPIDO
    assert almacen.bitacora_integra()


def test_jev_reintento_no_duplica_y_error_de_esquema_si_cuenta():
    almacen = Almacen(ejemplos=False)
    respuestas = [HTTPError('url', 429, 'limited', {}, None),
        {'model': 'jev-1.13.0', 'usage': {'input_tokens': 5, 'output_tokens': 0}, 'answers': {}}]
    def transporte(_):
        r = respuestas.pop(0)
        if isinstance(r, Exception): raise r
        return r
    jev = ClienteJev('test', transporte=transporte, esperar=lambda _: None, registrar_uso=almacen.registrar_uso_ia)
    with pytest.raises(FalloAgente):
        jev.evaluar({}, {'prueba': {'type': 'noul'}})
    resumen = resumir(almacen.bitacora, persistente=False)
    assert resumen.llamadas == 1
    assert resumen.proveedores[1].tokens_entrada == 5
    assert resumen.costo_usd == pytest.approx(.00000021)


def test_agregado_no_duplica_trazas_y_separa_tarifa_desconocida():
    almacen = Almacen(ejemplos=False)
    for proveedor, modelo, costo in [('claude', 'conocido', .01), ('jev', 'jev-1.13.0', .000042), ('claude', 'nuevo', None)]:
        almacen.registrar_uso_ia(dict(proveedor=proveedor, modelo=modelo, tokens_entrada=1000, tokens_salida=10, costo_usd=costo))
    almacen.registrar('paquete_creado', None, {'tokens': 3030, 'costo_usd': .010042})
    resumen = resumir(almacen.bitacora, persistente=True)
    assert resumen.llamadas == 3 and resumen.tokens == 3030
    assert resumen.costo_usd == pytest.approx(.010042)
    assert resumen.llamadas_sin_tarifa == 1
    assert resumen.proveedores[0].llamadas == 2
    assert resumen.persistente and resumen.desde <= resumen.hasta


@pytest.mark.parametrize('cache,modelo', [(25, MODELO_RAPIDO), (0, 'modelo-desconocido')])
def test_cache_o_modelo_sin_tarifa_no_inventan_costo(cache, modelo):
    registros = []
    respuesta = SimpleNamespace(model=modelo, usage=SimpleNamespace(input_tokens=100, output_tokens=10,
        cache_read_input_tokens=cache), stop_reason='end_turn', parsed_output=Texto(texto='ok'))
    cliente = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=lambda **_: respuesta)))
    ClaudeAnthropic(cliente=cliente, registrar_uso=registros.append).estructurado(
        modelo=MODELO_RAPIDO, sistema='s', mensajes=[], esquema=Texto)
    assert registros[0]['costo_usd'] is None
    assert registros[0]['tokens_entrada'] == 100 + cache


def test_endpoint_vacio_y_con_uso(monkeypatch):
    almacen = Almacen(ejemplos=False)
    monkeypatch.setattr(api, 'almacen', almacen)
    cliente = TestClient(api.app)
    vacio = cliente.get('/consumo-ia')
    assert vacio.status_code == 200
    assert vacio.json()['llamadas'] == 0 and vacio.json()['desde'] is None
    assert len(vacio.json()['proveedores']) == 3
    almacen.registrar_uso_ia(dict(proveedor='jev', modelo='jev-1.13.0', tokens_entrada=100, tokens_salida=5, costo_usd=.0000042))
    respuesta = cliente.get('/consumo-ia').json()
    assert respuesta['llamadas'] == 1 and respuesta['tokens'] == 105
    assert respuesta['proveedores'][1]['costo_usd'] == .0000042
