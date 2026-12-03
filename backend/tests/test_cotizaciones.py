"""Recorridos de la simulación de cotizaciones por la API pública."""

import pytest
from fastapi.testclient import TestClient

from plataforma import app as api

BASE = "/simulacion/cotizaciones"
VENDEDOR = {"usuario": "V01", "rol": "vendedor"}
SUPERVISOR = {"usuario": "S01", "rol": "supervisor_comercial"}


def datos(neto: int, costo: int = 7000):
    return {"segmento": "Minoristas", "lista_cop": 10000, "neto_cop": neto, "costo_cop": costo}


def evento(cliente, ident, accion, actor=VENDEDOR, **campos):
    return cliente.post(f"{BASE}/{ident}/eventos", json={**actor, "accion": accion, **campos})


def registrar(cliente, ident, etapa, fecha, **campos):
    return evento(cliente, ident, "registrar_etapa", etapa=etapa, fecha_hecho=fecha,
                  evidencia="Registro comercial de la simulación", **campos)


def estado(cliente):
    return cliente.get(f"{BASE}/vendedores/V01").json()


@pytest.fixture
def cliente(monkeypatch):
    monkeypatch.setattr(api, "fuente", None)
    cliente = TestClient(api.app)
    assert cliente.post("/simulacion/reiniciar", params={"dia": "2026-02-02"}).status_code == 200
    return cliente


def test_reincidencia_desde_preparacion_y_cotizacion_aceptada(cliente):
    assert evento(cliente, "C1", "preparar", datos=datos(8800)).status_code == 200
    for _ in range(2):
        bloqueo = evento(cliente, "C1", "emitir", version=1).json()
        assert bloqueo["resultado"] == "emision_bloqueada"
        assert bloqueo["cotizacion"]["estado_comercial"] == "en_preparacion"
        assert len(bloqueo["cotizacion"]["incidencias"]) == 1
    assert estado(cliente)["restriccion"]["estado"] == "inactiva"
    assert estado(cliente)["semanas_con_incidencia"] == ["2026-02-02"]

    assert cliente.post("/simulacion/avanzar", params={"dias": 7}).status_code == 200
    aceptada = registrar(cliente, "C2", "aceptada", "2026-02-09", datos=datos(8800),
                         autorizacion_previa="ausente").json()
    assert aceptada["cotizacion"]["estado_comercial"] == "aceptada"
    assert aceptada["cotizacion"]["revision_compromiso_pendiente"] is True
    assert aceptada["restriccion"]["estado"] == "activa"
    assert aceptada["restriccion"]["activa_desde"] == "2026-02-09"

    sin_autoridad = evento(cliente, "C2", "resolver_compromiso", version=1, decision="mantener", motivo="Prueba")
    assert sin_autoridad.status_code == 403
    revisada = evento(cliente, "C2", "resolver_compromiso", SUPERVISOR, version=1, decision="mantener",
                       motivo="Conservar el compromiso documentado").json()
    assert revisada["cotizacion"]["estado_comercial"] == "aceptada"
    assert revisada["cotizacion"]["tratamiento"]["decision"] == "mantener"
    repetida = registrar(cliente, "C2", "aceptada", "2026-02-09", version=1).json()
    assert repetida["cotizacion"]["revision_compromiso_pendiente"] is False

    assert cliente.post("/simulacion/avanzar", params={"dias": 7}).status_code == 200
    venta = registrar(cliente, "C2", "venta_registrada", "2026-02-16", version=1).json()
    assert venta["cotizacion"]["estado_comercial"] == "venta_registrada"
    assert len(venta["cotizacion"]["incidencias"]) == 1
    assert estado(cliente)["semanas_con_incidencia"] == ["2026-02-02", "2026-02-09"]

    assert evento(cliente, "C3", "preparar", datos=datos(9500)).status_code == 200
    pendiente = evento(cliente, "C3", "emitir", version=1).json()
    assert pendiente["resultado"] == "emision_bloqueada"
    assert pendiente["cotizacion"]["incidencias"] == []
    assert evento(cliente, "C3", "solicitar_revision", version=1).status_code == 200
    assert evento(cliente, "C3", "resolver_revision", SUPERVISOR, version=1,
                  decision="autorizar", motivo="Revisión previa").status_code == 200
    emitida = evento(cliente, "C3", "emitir", version=1).json()
    assert emitida["resultado"] == "emitida"
    assert emitida["cotizacion"]["estado_comercial"] == "enviada"
    assert emitida["restriccion"]["estado"] == "activa"
    assert evento(cliente, "C3", "emitir", version=1).json() == emitida
    assert cliente.get("/bitacora").json()["integra"] is True


def test_aprobacion_especial_es_previa_y_corresponde_a_la_version(cliente):
    assert evento(cliente, "C1", "preparar", datos=datos(8800)).status_code == 200
    assert evento(cliente, "C1", "solicitar_revision", version=1).status_code == 200
    assert estado(cliente)["semanas_con_incidencia"] == []
    assert evento(cliente, "C1", "resolver_revision", {**SUPERVISOR, "usuario": "V01"}, version=1,
                  decision="autorizar", motivo="Autoaprobación").status_code == 403
    assert evento(cliente, "C1", "resolver_revision", SUPERVISOR, version=1,
                  decision="autorizar", motivo="Dentro del tope especial").status_code == 200
    editada = evento(cliente, "C1", "preparar", version=1, datos=datos(8750)).json()
    assert editada["cotizacion"]["version"] == 2
    assert editada["cotizacion"]["revision"]["estado"] == "sin_solicitud"
    assert evento(cliente, "C1", "emitir", version=1).status_code == 409
    assert evento(cliente, "C1", "solicitar_revision", version=2).status_code == 200
    assert evento(cliente, "C1", "resolver_revision", SUPERVISOR, version=2,
                  decision="autorizar", motivo="Revisión de los términos actualizados").status_code == 200
    assert evento(cliente, "C1", "emitir", version=2).json()["resultado"] == "emitida"
    assert estado(cliente)["semanas_con_incidencia"] == []


@pytest.mark.parametrize("neto,costo", [(8500, 7000), (9500, 9900)])
def test_supervisor_no_puede_autorizar_fuera_de_su_delegacion(cliente, neto, costo):
    assert evento(cliente, "C1", "preparar", datos=datos(neto, costo)).status_code == 200
    assert evento(cliente, "C1", "solicitar_revision", version=1).status_code == 200
    error = evento(cliente, "C1", "resolver_revision", SUPERVISOR, version=1,
                   decision="autorizar", motivo="Fuera de mi delegación")
    assert error.status_code == 409
    assert error.json()["codigo"] == "autorizacion_no_permitida"
    assert cliente.get(f"{BASE}/C1").json()["cotizacion"]["revision"]["estado"] == "pendiente"


def test_rectificacion_preserva_hechos_y_requiere_levantamiento_por_supervisor(cliente):
    assert registrar(cliente, "C1", "enviada", "2026-02-02", datos=datos(8800),
                     autorizacion_previa="ausente").status_code == 200
    assert cliente.post("/simulacion/avanzar", params={"dias": 7}).status_code == 200
    assert registrar(cliente, "C2", "aceptada", "2026-02-09", datos=datos(8800),
                     autorizacion_previa="ausente").status_code == 200
    levantar = f"{BASE}/vendedores/V01/levantar-restriccion"
    assert cliente.post(levantar, json={**SUPERVISOR, "motivo": "Anticipado"}).status_code == 409
    tardia = evento(cliente, "C2", "rectificar", SUPERVISOR, version=1, autorizacion_previa_fecha="2026-02-10",
                    evidencia="Autorización posterior")
    assert tardia.status_code == 409
    assert tardia.json()["codigo"] == "autorizacion_posterior"

    corregida = evento(cliente, "C2", "rectificar", SUPERVISOR, version=1, datos_verificados=datos(9000),
                       evidencia="Corrección del neto en la fuente").json()
    assert corregida["cotizacion"]["estado_comercial"] == "aceptada"
    assert corregida["cotizacion"]["datos"]["neto_cop"] == 8800
    assert corregida["cotizacion"]["datos_verificados"]["neto_cop"] == 9000
    assert corregida["cotizacion"]["incidencias"][0]["vigente"] is False
    assert corregida["restriccion"]["estado"] == "en_reevaluacion"

    assert evento(cliente, "C3", "preparar", datos=datos(9500)).status_code == 200
    assert evento(cliente, "C3", "emitir", version=1).json()["resultado"] == "emision_bloqueada"
    assert cliente.post(levantar, json={**VENDEDOR, "motivo": "Solicitado"}).status_code == 403
    assert cliente.post(levantar, json={**SUPERVISOR, "motivo": "Se verificó el nuevo neto"}).status_code == 200
    assert estado(cliente)["restriccion"]["estado"] == "inactiva"
    assert evento(cliente, "C3", "emitir", version=1).json()["resultado"] == "emitida"


def test_evidencia_incompleta_y_reconstruccion_de_etapas(cliente):
    assert cliente.post("/simulacion/avanzar", params={"dias": 7}).status_code == 200
    aceptada = registrar(cliente, "C1", "aceptada", "2026-02-09", datos=datos(8800)).json()
    assert aceptada["evaluacion"]["resultado"] == "indeterminada"
    assert estado(cliente)["semanas_con_incidencia"] == []
    enviada = registrar(cliente, "C1", "enviada", "2026-02-02", version=1, autorizacion_previa="ausente").json()
    assert enviada["cotizacion"]["estado_comercial"] == "aceptada"
    assert enviada["cotizacion"]["incidencias"][0]["fecha_hecho"] == "2026-02-02"
    assert estado(cliente)["semanas_con_incidencia"] == ["2026-02-02"]
    aprobacion = evento(cliente, "C1", "rectificar", SUPERVISOR, version=1, autorizacion_previa_fecha="2026-02-02",
                        evidencia="Aprobación encontrada, previa al envío").json()
    assert aprobacion["evaluacion"]["resultado"] == "cumple"
    assert aprobacion["cotizacion"]["incidencias"][0]["vigente"] is False
    assert estado(cliente)["semanas_con_incidencia"] == []


def test_distintas_semanas_y_vendedores_no_crean_reincidencia(cliente):
    registrar(cliente, "C1", "enviada", "2026-02-02", datos=datos(8800), autorizacion_previa="ausente")
    assert cliente.post("/simulacion/avanzar", params={"dias": 14}).status_code == 200
    evento(cliente, "C2", "registrar_etapa", {**VENDEDOR, "usuario": "V02"}, etapa="enviada",
           fecha_hecho="2026-02-09", datos=datos(8800), autorizacion_previa="ausente", evidencia="Otro vendedor")
    registrar(cliente, "C3", "enviada", "2026-02-16", datos=datos(8800), autorizacion_previa="ausente")
    assert estado(cliente)["semanas_con_incidencia"] == ["2026-02-02", "2026-02-16"]
    assert estado(cliente)["restriccion"]["estado"] == "inactiva"
    assert cliente.get(f"{BASE}/vendedores/V02").json()["restriccion"]["estado"] == "inactiva"


def test_segunda_incidencia_preventiva_activa_restriccion_y_se_puede_rectificar(cliente):
    for ident in ("C1", "C2"):
        assert evento(cliente, ident, "preparar", datos=datos(8800)).status_code == 200
        bloqueada = evento(cliente, ident, "emitir", version=1).json()
        assert bloqueada["resultado"] == "emision_bloqueada"
        if ident == "C1":
            assert cliente.post("/simulacion/avanzar", params={"dias": 7}).status_code == 200
    assert bloqueada["restriccion"]["estado"] == "activa"

    observada = registrar(cliente, "C3", "enviada", "2026-02-09", datos=datos(9500)).json()
    assert observada["evaluacion"]["resultado"] == "cumple"
    assert observada["cotizacion"]["revision_compromiso_pendiente"] is True
    assert observada["cotizacion"]["incidencias"] == []
    assert "revisión previa" in observada["cotizacion"]["motivo_revision_compromiso"]

    corregida = evento(cliente, "C2", "rectificar", SUPERVISOR, version=1, sobre="intento_de_emision",
                       datos_verificados=datos(9000), evidencia="Neto verificado").json()
    assert corregida["cotizacion"]["estado_comercial"] == "en_preparacion"
    assert corregida["cotizacion"]["incidencias"][0]["vigente"] is False
    assert corregida["restriccion"]["estado"] == "en_reevaluacion"
