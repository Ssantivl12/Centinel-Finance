import json
import os
from datetime import date, timedelta

import psycopg
from fastapi.testclient import TestClient

from agentes.orquestador import Orquestador
from contratos.alerta import Alerta, EstadoAlerta, Metrica, PoliticaRef, Severidad, TipoAlerta, transicion_valida
from contratos.api import VerificacionResultado
from plataforma import app as aplicacion
from plataforma.almacen import DATOS_EJEMPLO
from plataforma.app import almacen, app
from tests.falsos import ClaudeFalso, guion_ok
from vigia import DatosNoDisponibles
from vigia.deteccion import Deteccion, Fusion

cliente = TestClient(app)
USUARIO = {"version_paquete": 1, "usuario": "gerente", "rol": "gerencia"}


def test_datos_de_ejemplo_cumplen_contratos_y_referencias():
    assert almacen.alertas
    for alerta in almacen.alertas.values():
        refs = set(alerta.evidence_refs) | set(alerta.impacto.query_ids) | {m.query_id for m in alerta.metricas}
        assert refs <= almacen.consultas.keys(), alerta.alert_id


def test_paquete_de_prueba_cita_consultas_existentes(propuesta_a0001):
    paquete = almacen.paquetes["A-0001"]
    assert {a.query_id for a in paquete.afirmaciones} <= almacen.consultas.keys()


def test_bandeja_ordenada_por_impacto_y_total():
    cuerpo = cliente.get("/alertas", params={"bandeja": "bandeja"}).json()
    montos = [a["impacto"]["monto_cop"] for a in cuerpo["alertas"]]
    assert montos == sorted(montos, reverse=True)
    assert cuerpo["total_en_riesgo_cop"] == sum(montos)
    assert all(a["bandeja"] == "bandeja" for a in cuerpo["alertas"])


def test_detalle_trae_paquete_y_consultas_citadas(propuesta_a0001):
    cuerpo = cliente.get("/alertas/A-0001").json()
    citadas = {a["query_id"] for a in cuerpo["paquete"]["afirmaciones"]}
    assert citadas <= {c["query_id"] for c in cuerpo["consultas"]}


def test_alerta_inexistente_devuelve_error_uniforme():
    r = cliente.get("/alertas/NO-EXISTE")
    assert r.status_code == 404
    assert r.json()["codigo"] == "no_encontrada"


def test_aprobar_sin_pausa_no_deja_decision_huerfana(propuesta_a0001):
    r = cliente.post("/alertas/A-0001/decision", json={"decision": "aprobar", "accion_id": "pedidos_solo_contado", **USUARIO})
    assert r.status_code == 409 and r.json()["codigo"] == "sin_pausa"
    assert almacen.alertas["A-0001"].estado == "propuesta"
    assert not almacen.decisiones and not almacen.sandbox


def test_aprobar_cambia_estado_y_queda_en_bitacora_integra(monkeypatch):
    _con_orquestador_falso(monkeypatch)
    assert cliente.post("/alertas/A-0001/analizar").status_code == 202
    r = cliente.post("/alertas/A-0001/decision", json={"decision": "aprobar", "accion_id": "pedidos_solo_contado", **USUARIO})
    assert r.status_code == 200 and r.json()["estado"] == "aprobada"
    bit = cliente.get("/bitacora", params={"alert_id": "A-0001"}).json()
    assert bit["integra"] is True
    assert {"cambio_estado", "decision_humana", "accion_ejecutada"} <= {e["tipo"] for e in bit["eventos"]}


def test_rechazar_sin_motivo_es_invalido(propuesta_a0001):
    r = cliente.post("/alertas/A-0001/decision", json={"decision": "rechazar", **USUARIO})
    assert r.status_code == 422 and r.json()["codigo"] == "validacion"


def test_decidir_fuera_de_propuesta_es_conflicto():
    r = cliente.post("/alertas/A-0003/decision", json={"decision": "rechazar", "motivo": "No aplica en esta bodega", **USUARIO})
    assert r.status_code == 409 and r.json()["codigo"] == "transicion_invalida"


def test_accion_fuera_de_alternativas_es_conflicto(propuesta_a0001):
    r = cliente.post("/alertas/A-0001/decision", json={"decision": "aprobar", "accion_id": "bloquear_todo", **USUARIO})
    assert r.status_code == 409 and r.json()["codigo"] == "accion_no_permitida"


def test_bitacora_detecta_manipulacion(propuesta_a0001):
    cliente.post("/alertas/A-0001/decision", json={"decision": "aprobar", "accion_id": "pedidos_solo_contado", **USUARIO})
    almacen.bitacora[0].datos["hacia"] = "rechazada"
    assert cliente.get("/bitacora").json()["integra"] is False


def test_reloj_no_pasa_del_ultimo_dia():
    almacen.reiniciar(None)
    assert cliente.post("/simulacion/avanzar", params={"dias": 5}).json()["fecha_simulada"] == "2026-09-30"
    assert cliente.post("/simulacion/reiniciar", params={"dia": "2027-01-01"}).status_code == 422


def test_ciclo_de_vida():
    assert transicion_valida(EstadoAlerta.propuesta, EstadoAlerta.aprobada)
    assert not transicion_valida(EstadoAlerta.nueva, EstadoAlerta.aprobada)
    assert transicion_valida(EstadoAlerta.resuelta, EstadoAlerta.error)



def _con_orquestador_falso(monkeypatch):
    def evidencia(alerta, escenario):
        return [almacen.consultas[q] for q in ("Q-0001", "Q-0002", "Q-0003")]
    monkeypatch.setattr(aplicacion, "orquestador", Orquestador(ClaudeFalso(guion_ok()), almacen, evidencia))


def test_analizar_sin_credenciales_responde_503(monkeypatch):
    monkeypatch.setattr(aplicacion, "orquestador", None)
    r = cliente.post("/alertas/A-0001/analizar")
    assert r.status_code == 503 and r.json()["codigo"] == "sin_credenciales"


def test_analizar_tipo_no_soportado_es_conflicto(monkeypatch):
    _con_orquestador_falso(monkeypatch)
    sin_escenario = almacen.alertas["A-0007"].model_copy(update={"alert_id": "A-9000", "tipo": TipoAlerta.oc_retrasada})
    monkeypatch.setitem(almacen.alertas, "A-9000", sin_escenario)
    r = cliente.post("/alertas/A-9000/analizar")
    assert r.status_code == 409 and r.json()["codigo"] == "tipo_no_soportado"


def test_analizar_y_aprobar_extremo_a_extremo(monkeypatch):
    _con_orquestador_falso(monkeypatch)
    assert cliente.post("/alertas/A-0001/analizar").status_code == 202
    detalle = cliente.get("/alertas/A-0001").json()
    assert detalle["alerta"]["estado"] == "propuesta" and detalle["paquete"]["recomendacion"]["estratega_accion_id"]
    r = cliente.post("/alertas/A-0001/decision", json={"decision": "aprobar", "accion_id": "pedidos_solo_contado", **USUARIO})
    assert r.status_code == 200
    assert cliente.get("/alertas/A-0001").json()["alerta"]["estado"] == "ejecutada"


def test_reanalizar_propuesta_genera_otra_version(monkeypatch):
    _con_orquestador_falso(monkeypatch)
    cliente.post("/alertas/A-0001/analizar")
    version = almacen.paquetes['A-0001'].version_paquete
    _con_orquestador_falso(monkeypatch)
    r = cliente.post("/alertas/A-0001/analizar")
    assert r.status_code == 202
    assert almacen.paquetes['A-0001'].version_paquete == version + 1


def test_decision_durante_el_analisis_es_conflicto(monkeypatch):
    _con_orquestador_falso(monkeypatch)
    almacen.cambiar_estado("A-0001", EstadoAlerta.en_analisis, "prueba")
    r = cliente.post("/alertas/A-0001/decision", json={"decision": "aprobar", "accion_id": "pedidos_solo_contado", **USUARIO})
    assert r.status_code == 409 and r.json()["codigo"] == "transicion_invalida"


def test_editar_con_parametros_no_permitidos_es_conflicto(monkeypatch):
    _con_orquestador_falso(monkeypatch)
    cliente.post("/alertas/A-0001/analizar")
    r = cliente.post("/alertas/A-0001/decision", json={
        "decision": "editar", "accion_id": "pedidos_solo_contado", "parametros": {"cliente_id": "C9999"}, **USUARIO})
    assert r.status_code == 409 and r.json()["codigo"] == "accion_no_permitida"
    assert cliente.get("/alertas/A-0001").json()["alerta"]["estado"] == "propuesta"


def _vigia_falso(cortes):
    """Detecta siempre la mora de C0496 con la alerta de ejemplo como plantilla."""
    plantilla = next(a for a in json.loads(DATOS_EJEMPLO.read_text(encoding="utf-8"))["alertas"]
                     if a["alert_id"] == "A-0001")

    def revisar(corte):
        cortes.append(corte)
        armar = lambda alert_id: Alerta.model_validate({**plantilla, "alert_id": alert_id, "fecha_simulada": corte})
        return [Deteccion(tipo=TipoAlerta.mora_creciente, clave_causa="cliente:C0496", consultas=[], armar=armar)]
    return revisar


def test_reiniciar_en_un_dia_descarta_alertas_de_ejemplo_posteriores():
    cliente.post("/simulacion/reiniciar", params={"dia": "2026-07-12"})
    assert cliente.get("/alertas").json()["alertas"] == []


def test_avanzar_detecta_una_sola_alerta_por_causa_y_la_analiza(monkeypatch):
    _con_orquestador_falso(monkeypatch)
    cortes = []
    monkeypatch.setattr(aplicacion, "vigia", _vigia_falso(cortes))
    cliente.post("/simulacion/reiniciar", params={"dia": "2026-07-12"})
    r = cliente.post("/simulacion/avanzar").json()
    assert r["fecha_simulada"] == "2026-07-13" and len(r["alertas_creadas"]) == 1
    alerta = cliente.get(f"/alertas/{r['alertas_creadas'][0]}").json()["alerta"]
    assert alerta["estado"] == "propuesta" and alerta["fecha_simulada"] == "2026-07-13"
    assert cliente.post("/simulacion/avanzar", params={"dias": 3}).json()["alertas_creadas"] == []
    assert cortes == [date(2026, 7, 13), date(2026, 7, 16)]


def test_sin_orquestador_la_alerta_detectada_queda_nueva(monkeypatch):
    monkeypatch.setattr(aplicacion, "vigia", _vigia_falso([]))
    cliente.post("/simulacion/reiniciar", params={"dia": "2026-07-12"})
    (alert_id,) = cliente.post("/simulacion/avanzar").json()["alertas_creadas"]
    assert almacen.alertas[alert_id].estado == EstadoAlerta.nueva


def test_si_el_vigia_no_alcanza_la_base_el_reloj_no_avanza(monkeypatch):
    def caido(corte):
        raise DatosNoDisponibles("No se pudo consultar la base de datos (OperationalError)")
    monkeypatch.setattr(aplicacion, "vigia", caido)
    cliente.post("/simulacion/reiniciar", params={"dia": "2026-07-12"})
    r = cliente.post("/simulacion/avanzar")
    assert r.status_code == 503 and r.json()["codigo"] == "datos_no_disponibles"
    assert cliente.get("/simulacion").json()["fecha_simulada"] == "2026-07-12"


def test_vista_faltante_en_la_fuente_responde_503_con_la_migracion_y_no_avanza(monkeypatch):
    def sin_vista(corte):
        raise psycopg.errors.UndefinedTable('relation "centinela.v_eventos_pedidos" does not exist')
    monkeypatch.setattr(aplicacion, "vigia", None)
    monkeypatch.setattr(aplicacion, "monitor", None)
    monkeypatch.setattr(aplicacion, "fuente", sin_vista)
    cliente.post("/simulacion/reiniciar", params={"dia": "2026-07-12"})
    r = cliente.post("/simulacion/avanzar")
    assert r.status_code == 503 and r.json()["codigo"] == "datos_no_disponibles"
    assert "UndefinedTable" in r.json()["mensaje"] and "migraciones" in r.json()["mensaje"]
    assert cliente.get("/simulacion").json()["fecha_simulada"] == "2026-07-12"


def test_control_de_cartera_sin_base_responde_503(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    r = cliente.get("/cartera/control")
    assert r.status_code == 503 and r.json()["codigo"] == "sin_base"


def _monitor_falso(llamadas, resultados):
    """Verificación guionada por horizonte; cita una consulta registrada propia."""
    def verificar(alerta, ejecucion, horizonte):
        llamadas.append((ejecucion, horizonte))
        consulta = almacen.consultas["Q-0003"].model_copy(update={"query_id": f"Q-seg-{horizonte}"})
        seguimiento = VerificacionResultado(
            horizonte_dias=horizonte, fecha_ejecucion=ejecucion, fecha_revision=ejecucion + timedelta(days=horizonte),
            resultado=resultados[horizonte], etiqueta="pagó", problema_activo=False, resumen="Revisión de prueba.",
            metricas=[Metrica(nombre="pct_recuperado", valor=100, unidad="%", query_id=consulta.query_id)])
        return seguimiento, [consulta]
    return verificar


def _alerta_ejecutada(monkeypatch) -> str:
    """Detecta el 2026-07-13, analiza con el Claude falso y aprueba: queda ejecutada ese día simulado."""
    _con_orquestador_falso(monkeypatch)
    monkeypatch.setattr(aplicacion, "vigia", _vigia_falso([]))
    cliente.post("/simulacion/reiniciar", params={"dia": "2026-07-12"})
    (alert_id,) = cliente.post("/simulacion/avanzar").json()["alertas_creadas"]
    cliente.post(f"/alertas/{alert_id}/decision", json={"decision": "aprobar", "accion_id": "pedidos_solo_contado", **USUARIO})
    assert almacen.alertas[alert_id].estado == EstadoAlerta.ejecutada
    return alert_id


def test_verifica_resultado_en_cada_horizonte_y_cierra_al_resolverse(monkeypatch):
    alert_id = _alerta_ejecutada(monkeypatch)
    llamadas = []
    monkeypatch.setattr(aplicacion, "monitor", _monitor_falso(llamadas, {7: "en_curso", 30: "resuelta", 60: "sin_resolver"}))
    cliente.post("/simulacion/avanzar", params={"dias": 6})
    assert llamadas == []
    cliente.post("/simulacion/avanzar", params={"dias": 31})
    cliente.post("/simulacion/avanzar", params={"dias": 31})
    ejecucion = date(2026, 7, 13)
    assert llamadas == [(ejecucion, 7), (ejecucion, 30)]
    detalle = cliente.get(f"/alertas/{alert_id}").json()
    assert detalle["alerta"]["estado"] == "resuelta"
    assert [s["horizonte_dias"] for s in detalle["verificaciones"]] == [7, 30]
    assert {"Q-seg-7", "Q-seg-30"} <= {c["query_id"] for c in detalle["consultas"]}
    assert cliente.get("/bitacora").json()["integra"] is True


def test_si_la_verificacion_no_alcanza_la_base_nada_cambia(monkeypatch):
    alert_id = _alerta_ejecutada(monkeypatch)
    def caido(alerta, ejecucion, horizonte):
        raise DatosNoDisponibles("No se pudo consultar la base de datos (OperationalError)")
    monkeypatch.setattr(aplicacion, "monitor", caido)
    r = cliente.post("/simulacion/avanzar", params={"dias": 7})
    assert r.status_code == 503 and cliente.get("/simulacion").json()["fecha_simulada"] == "2026-07-13"
    assert almacen.verificaciones == {} and almacen.alertas[alert_id].estado == EstadoAlerta.ejecutada


def _deteccion(tipo, clave, corte, bandeja="bandeja", **extra):
    plantilla = next(a for a in json.loads(DATOS_EJEMPLO.read_text(encoding="utf-8"))["alertas"]
                     if a["alert_id"] == "A-0001")
    armar = lambda alert_id: Alerta.model_validate({**plantilla, "alert_id": alert_id, "tipo": tipo, "clave_causa": clave,
                                                    "bandeja": bandeja, "fecha_simulada": corte})
    return Deteccion(tipo=tipo, clave_causa=clave, consultas=[], armar=armar, **extra)


def test_cartera_se_suprime_con_tendencia_abierta_y_la_concentracion_se_fusiona(monkeypatch):
    cubierta = (TipoAlerta.mora_creciente, "cliente:C0496")
    concentracion = Fusion(tipo=TipoAlerta.mora_creciente, clave_causa="cliente:C0496", severidad=Severidad.critica,
                           metricas=[Metrica(nombre="concentracion_cartera", valor=14.1, unidad="%", query_id="Q-0003")],
                           politica_refs=[PoliticaRef(codigo="FIN-POL-004", seccion="5")])
    monkeypatch.setattr(aplicacion, "vigia", lambda corte: [
        _deteccion(TipoAlerta.mora_creciente, "cliente:C0496", corte),
        _deteccion(TipoAlerta.cartera_vencida, "cliente:C0496:tramo:16_30", corte, "digest", suprimida_por=cubierta),
        _deteccion(TipoAlerta.concentracion_cartera, "cliente:C0496", corte, fusion=concentracion),
    ])
    cliente.post("/simulacion/reiniciar", params={"dia": "2026-07-12"})
    (alert_id,) = cliente.post("/simulacion/avanzar").json()["alertas_creadas"]
    alerta = almacen.alertas[alert_id]
    assert alerta.tipo == "mora_creciente" and alerta.alertas_agrupadas == 2 and alerta.severidad == "critica"
    assert "concentracion_cartera" in {m.nombre for m in alerta.metricas}
    assert cliente.post("/simulacion/avanzar").json()["alertas_creadas"] == []
    assert almacen.alertas[alert_id].alertas_agrupadas == 2


def test_sin_tendencia_abierta_la_concentracion_crea_su_alerta_y_el_digest_no_se_analiza_solo(monkeypatch):
    _con_orquestador_falso(monkeypatch)
    fusion = Fusion(tipo=TipoAlerta.mora_creciente, clave_causa="cliente:C0061", severidad=Severidad.critica,
                    metricas=[], politica_refs=[])
    monkeypatch.setattr(aplicacion, "vigia", lambda corte: [
        _deteccion(TipoAlerta.cartera_vencida, "cliente:C0061:tramo:mas_60", corte, "digest"),
        _deteccion(TipoAlerta.concentracion_cartera, "cliente:C0061", corte, fusion=fusion),
    ])
    cliente.post("/simulacion/reiniciar", params={"dia": "2026-07-12"})
    digest, propia = (almacen.alertas[i] for i in cliente.post("/simulacion/avanzar").json()["alertas_creadas"])
    assert digest.estado == EstadoAlerta.nueva
    assert propia.tipo == "concentracion_cartera" and propia.estado == EstadoAlerta.propuesta


def _fuente_al_corte(monkeypatch, barridos):
    """Fuente falsa: registra el corte de cada barrido de snapshot sin leer datos."""
    monkeypatch.setattr(aplicacion, "fuente", lambda corte: corte)
    monkeypatch.setattr(aplicacion, "_barrer_todo", lambda snapshot: barridos.append(snapshot) or [])


def test_actualizar_lleva_al_ultimo_dia_con_datos_y_detecta_una_sola_vez(monkeypatch):
    cortes, barridos = [], []
    monkeypatch.setattr(aplicacion, "vigia", _vigia_falso(cortes))
    _fuente_al_corte(monkeypatch, barridos)
    cliente.post("/simulacion/reiniciar", params={"dia": "2026-07-12"})
    r = cliente.post("/corte/actualizar").json()
    assert r["fecha_simulada"] == "2026-09-30" and len(r["alertas_creadas"]) == 1
    assert cliente.post("/corte/actualizar").json() == {"fecha_simulada": "2026-09-30", "alertas_creadas": []}
    assert cortes == barridos == [date(2026, 9, 30), date(2026, 9, 30)]


def test_actualizar_sin_fuente_responde_503():
    r = cliente.post("/corte/actualizar")
    assert r.status_code == 503 and r.json()["codigo"] == "sin_fuente"


def test_al_iniciar_la_api_se_pone_al_dia_con_la_fuente(monkeypatch):
    cortes, barridos = [], []
    monkeypatch.setattr(aplicacion, "vigia", _vigia_falso(cortes))
    _fuente_al_corte(monkeypatch, barridos)
    cliente.post("/simulacion/reiniciar", params={"dia": "2026-07-12"})
    with TestClient(app) as iniciado:
        assert iniciado.get("/simulacion").json()["fecha_simulada"] == "2026-09-30"
    with TestClient(app):
        pass
    assert cortes == barridos == [date(2026, 9, 30)]


def test_el_env_de_la_raiz_no_pisa_variables_del_proceso(monkeypatch, tmp_path):
    from plataforma.entorno import cargar_entorno
    archivo = tmp_path / ".env"
    archivo.write_text("CENTINELA_PRUEBA_A=archivo\nCENTINELA_PRUEBA_B=archivo\n", encoding="utf-8")
    monkeypatch.setenv("CENTINELA_PRUEBA_B", "proceso")
    monkeypatch.delenv("CENTINELA_PRUEBA_A", raising=False)
    monkeypatch.setenv("CENTINELA_ENV_FILE", "")
    cargar_entorno()
    assert "CENTINELA_PRUEBA_A" not in os.environ
    monkeypatch.setenv("CENTINELA_ENV_FILE", str(archivo))
    cargar_entorno()
    assert os.environ["CENTINELA_PRUEBA_A"] == "archivo" and os.environ["CENTINELA_PRUEBA_B"] == "proceso"
    monkeypatch.delenv("CENTINELA_PRUEBA_A")


def test_revisar_datos_reintenta_los_analisis_fallidos(monkeypatch):
    _con_orquestador_falso(monkeypatch)
    monkeypatch.setattr(aplicacion, "vigia", None)
    _fuente_al_corte(monkeypatch, [])
    almacen.cambiar_estado("A-0001", EstadoAlerta.en_analisis, "prueba")
    almacen.cambiar_estado("A-0001", EstadoAlerta.error, "orquestador")
    r = cliente.post("/corte/actualizar").json()
    assert r["alertas_creadas"] == [] and almacen.alertas["A-0001"].estado == "propuesta"
