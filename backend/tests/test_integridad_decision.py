from datetime import timedelta
from types import SimpleNamespace

import pytest

from agentes.escenarios import ESCENARIOS
from agentes.vigencia import huella_cartera
from agentes.recuperacion_politicas import recuperar
from contratos.alerta import EstadoAlerta
from plataforma.trabajos import procesar_uno
from tests.test_api import USUARIO, _con_orquestador_falso, almacen, aplicacion, cliente


RUTA = "/alertas/A-0001"
APROBAR = {**USUARIO, "decision": "aprobar", "accion_id": "pedidos_solo_contado"}


def propuesta(monkeypatch):
    _con_orquestador_falso(monkeypatch)
    assert cliente.post(RUTA + "/analizar").status_code == 202
    assert almacen.alertas["A-0001"].estado == "propuesta"


def test_no_hereda_version_al_reanalizar(monkeypatch):
    propuesta(monkeypatch)
    propuesta(monkeypatch)
    assert cliente.post(RUTA + "/decision", json=APROBAR).status_code == 409
    sin_version = {k: v for k, v in APROBAR.items() if k != "version_paquete"}
    assert cliente.post(RUTA + "/decision", json=sin_version).status_code == 422
    assert not almacen.sandbox and not almacen.decisiones
    assert cliente.post(RUTA + "/decision", json={**APROBAR, "version_paquete": 2}).status_code == 200
    assert almacen.decisiones[-1]["version_paquete"] == 2


def test_tarea_directa_no_reescribe_evento_anterior(monkeypatch):
    propuesta(monkeypatch)
    assert cliente.post(RUTA + "/decision", json=APROBAR).status_code == 200
    tarea = next(iter(almacen.sandbox.values()))["artefactos"][0]
    entrada = dict(usuario="cfo", rol="gerencia", estado="realizada", fecha=str(almacen.fecha_simulada),
                   nota="Verificación realizada en sandbox")
    for _ in range(2):
        assert cliente.post(RUTA + "/tareas/" + tarea["paso_id"], json=entrada).status_code == 200
    bit = cliente.get("/bitacora").json()
    assert bit["integra"]
    assert sum(e["tipo"] == "tarea_actualizada" for e in bit["eventos"]) == 1
    assert next(e for e in bit["eventos"] if e["tipo"] == "accion_ejecutada")["datos"]["artefactos"][0]["estado"] == "borrador"


def test_cambio_corte_sin_snapshot_tambien_invalida(monkeypatch):
    propuesta(monkeypatch)
    almacen.fecha_simulada += timedelta(days=1)
    assert cliente.post(RUTA + "/decision", json=APROBAR).status_code == 409
    assert not almacen.sandbox and not almacen.decisiones


def test_trabajo_agotado_permite_reanalizar(monkeypatch):
    _con_orquestador_falso(monkeypatch)
    almacen.cambiar_estado("A-0001", EstadoAlerta.en_analisis, "vigia")
    ident = almacen.encolar("analizar", "A-0001")
    almacen.trabajos[ident].update(intentos=3, estado="ejecutando", lease_hasta="2020-01-01T00:00:00+00:00")
    almacen.hilos['A-0001'] = 'hilo-interrumpido'
    assert procesar_uno(almacen, aplicacion.orquestador)
    assert 'A-0001' not in almacen.hilos
    assert almacen.alertas["A-0001"].estado == "error"
    assert almacen.trabajos[ident]["estado"] == "error"
    propuesta(monkeypatch)


@pytest.mark.parametrize("tipo", ESCENARIOS)
def test_todo_escenario_resuelve_politicas(monkeypatch, tipo):
    a = almacen.alertas["A-0001"].model_copy(update={"tipo": tipo})
    e = ESCENARIOS[tipo]
    def buscar(**kw):
        assert kw["modulo"] == e.modulo_politicas
        return SimpleNamespace(perfil="local", catalogo_sha256="abc", resultados=[])
    monkeypatch.setattr("agentes.recuperacion_politicas.buscar_configurado", buscar)
    for modo in ("catalogo", "pgvector"):
        monkeypatch.setenv("POLITICAS_BUSQUEDA", modo)
        assert recuperar(a, e.politicas)[0] == e.politicas


@pytest.mark.parametrize("al_aprobar", [True, False])
def test_pago_durante_decision_o_espera_bloquea_sin_artefactos(monkeypatch, al_aprobar):
    from agentes.investigacion import EvidenciaCliente
    from agentes.orquestador import Orquestador
    from tests.falsos import ClaudeFalso, guion_ok

    qs = [almacen.consultas[q] for q in ("Q-0001", "Q-0002", "Q-0003")]
    qs.append(qs[0].model_copy(update={"nombre": "deteccion_mora", "query_id": "Q-tendencia"}))
    datos = EvidenciaCliente(None, lambda a, e: qs)
    orq = Orquestador(ClaudeFalso(guion_ok()), almacen, datos)
    monkeypatch.setattr(aplicacion, "orquestador", orq)
    assert cliente.post(RUTA + "/analizar").status_code == 202
    assert almacen.paquetes["A-0001"].data_version == huella_cartera(qs)
    def pago():
        qs[2] = qs[2].model_copy(update={"filas": []})
    if al_aprobar:
        pago()
    else:
        reanudar = orq.reanudar
        def con_pago(*args):
            pago()
            reanudar(*args)
        monkeypatch.setattr(orq, "reanudar", con_pago)
    r = cliente.post(RUTA + "/decision", json=APROBAR)
    assert r.status_code == (409 if al_aprobar else 200)
    assert not almacen.sandbox and almacen.alertas["A-0001"].estado == "propuesta"
    if not al_aprobar:
        assert any(e.tipo == "accion_bloqueada" for e in almacen.bitacora)


def test_reintento_de_decision_conserva_una_ejecucion_y_expediente(monkeypatch):
    propuesta(monkeypatch)
    base = {**APROBAR, "id_solicitud": "cfo-1"}
    for _ in range(2):
        assert cliente.post(RUTA + "/decision", json=base).status_code == 200
    assert cliente.post(RUTA + "/decision", json={**base, "usuario": "otro"}).status_code == 409
    assert len(almacen.decisiones) == len(almacen.sandbox) == 1
    almacen.alertas["A-0002"].relacionadas = ["A-0001"]
    previo = almacen._snapshot()
    vista = cliente.get(RUTA + "/expediente").json()
    assert [f["detalle"]["alerta"]["alert_id"] for f in vista["frentes"]] == ["A-0001", "A-0002"]
    assert vista["frentes"][0]["pasos_disponibles"] == ["pedidos_solo_contado-0"]
    assert vista["bitacora"]["integra"] and almacen._snapshot() == previo


def test_vigia_operativo_respeta_vigencia_financiera(monkeypatch):
    from datetime import date
    import vigia
    llamadas = []
    monkeypatch.setenv("DATABASE_URL", "fuente")
    monkeypatch.setattr(vigia, "vigia_postgres", lambda url: lambda corte: llamadas.append(corte) or [])
    revisar = vigia.crear_vigia()
    revisar(date(2025, 12, 31))
    revisar(date(2026, 1, 1))
    assert llamadas == [date(2026, 1, 1)]


@pytest.mark.parametrize("ejecutada", [True, False])
def test_reanudar_agotado_distingue_si_ya_hubo_efecto(monkeypatch, ejecutada):
    from contratos.paquete import DecisionHumana
    propuesta(monkeypatch)
    if ejecutada:
        assert cliente.post(RUTA + "/decision", json=APROBAR).status_code == 200
    else:
        almacen.decidir("A-0001", DecisionHumana.model_validate(APROBAR))
    trabajo = almacen.encolar("reanudar", "A-0001", APROBAR)
    almacen.trabajos[trabajo].update(intentos=3, estado="ejecutando", lease_hasta="2020-01-01T00:00:00+00:00")
    assert procesar_uno(almacen, aplicacion.orquestador)
    assert almacen.trabajos[trabajo]["estado"] == ("completado" if ejecutada else "error")
    assert almacen.alertas["A-0001"].estado == ("ejecutada" if ejecutada else "error")
    assert len(almacen.sandbox) == int(ejecutada)
    if not ejecutada:
        propuesta(monkeypatch)
        assert almacen.paquetes["A-0001"].version_paquete == 2
        assert cliente.post(RUTA + "/decision", json=APROBAR).status_code == 409
    assert almacen.bitacora_integra()
