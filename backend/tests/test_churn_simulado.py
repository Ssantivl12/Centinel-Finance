"""Comprueba el diagnóstico sintético y sus efectos por la API pública."""

import pytest
from fastapi.testclient import TestClient

from plataforma.app import app

BASE = "/simulacion/churn"
COMERCIAL = {"usuario": "comercial.demo", "rol": "comercial"}


@pytest.fixture
def cliente():
    cliente = TestClient(app)
    assert cliente.post("/simulacion/reiniciar", params={"dia": "2026-05-25"}).status_code == 200
    return cliente


def evento(cliente, letra, accion, **campos):
    return cliente.post(f"{BASE}/{letra}/eventos", json={"accion": accion, **campos})


def abrir(cliente, letra, variante="normal"):
    respuesta = cliente.post(f"{BASE}/{letra}/abrir", params={"variante": variante})
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def avanzar(cliente, dias=1):
    respuesta = cliente.post("/simulacion/avanzar", params={"dias": dias})
    assert respuesta.status_code == 200, respuesta.text


def aceptar(cliente, letra, version=1):
    respuesta = evento(cliente, letra, "decidir", version=version, decision="aceptar",
                       motivo="El siguiente paso corresponde a la evidencia", **COMERCIAL)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def bitacora(cliente, letra):
    resultado = cliente.get("/bitacora", params={"alert_id": f"CHURN-SIM-{letra}"}).json()
    assert resultado["integra"]
    return resultado["eventos"]


def test_misma_senal_distinto_siguiente_paso(cliente):
    sin_senal = cliente.post(f"{BASE}/A/abrir")
    assert sin_senal.status_code == 409
    assert cliente.get(f"{BASE}/A").status_code == 404
    avanzar(cliente)
    esperados = {"A": ("contactar_sujeto_a_condicion_de_pago", "solo_contado", "sin_faltante_detectado"),
                 "B": ("verificar_disponibilidad", "sin_restriccion_por_mora", "faltante"),
                 "C": ("contacto_diagnostico", "sin_restriccion_por_mora", "sin_faltante_detectado")}
    for letra, (intervencion, condicion, disponibilidad) in esperados.items():
        caso = abrir(cliente, letra)
        assert caso["estado_episodio"] == "ausencia_abierta"
        assert caso["evidencia"] == caso["planes"] == []
        assert (caso["senal"]["pedidos"], caso["senal"]["intervalo_dias"], caso["senal"]["dias_sin_comprar"]) == (10, 7, 22)
        assert caso["senal"]["recompra_esperada"] == "2026-05-11"
        plan = evento(cliente, letra, "investigar").json()["planes"][0]
        assert plan["tarea"] is None
        assert plan["diagnostico"]["causa"] == "desconocida"
        assert plan["diagnostico"]["intervencion"] == intervencion
        assert plan["diagnostico"]["condicion_pago"] == condicion
        assert plan["diagnostico"]["disponibilidad"] == disponibilidad
        if letra == "A":
            assert plan["diagnostico"]["politica_id"] == "FIN-POL-004-SEG-31-60"
            assert plan["diagnostico"]["dias_vencidos"] == 46
            assert plan["diagnostico"]["condicion_desde"] == "2026-05-11"
        assert evento(cliente, letra, "aplicar", version=1).status_code == 409
        sin_permiso = evento(cliente, letra, "decidir", version=1, decision="aceptar", usuario="compras.demo",
                             rol="compras", motivo="Revisión")
        assert sin_permiso.status_code == 403
        aceptar(cliente, letra)
        primera = evento(cliente, letra, "aplicar", version=1).json()
        tarea = primera["planes"][0]["tarea"]
        assert tarea["estado"] == "pendiente" and tarea["contacto"] is None
        assert tarea["fecha_revision"] == "2026-06-02"
        assert evento(cliente, letra, "aplicar", version=1).json() == primera
        assert cliente.get(f"{BASE}/{letra}").json() == primera
        tipos = [e["tipo"] for e in bitacora(cliente, letra)]
        assert tipos.count("churn_simulado_decision") == tipos.count("churn_simulado_tarea_creada") == 1
        assert "churn_simulado_contacto" not in tipos


@pytest.mark.parametrize("etapa", ["aprobado", "tarea_pendiente", "contacto_registrado"])
def test_pago_tardio_preserva_historia_y_revisa_la_intervencion(cliente, etapa):
    avanzar(cliente)
    abrir(cliente, "A")
    assert evento(cliente, "A", "investigar").status_code == 200
    aceptar(cliente, "A")
    contacto = {"version": 1, "resultado": "respondio", "nota": "El cliente pide validar el pago", **COMERCIAL}
    if etapa != "aprobado":
        assert evento(cliente, "A", "aplicar", version=1).status_code == 200
    if etapa == "contacto_registrado":
        assert evento(cliente, "A", "registrar_contacto", **contacto).status_code == 200
    assert evento(cliente, "A", "incorporar_hecho", hecho="pago_tardio").status_code == 409
    avanzar(cliente)
    caso = evento(cliente, "A", "incorporar_hecho", hecho="pago_tardio").json()
    anterior, nuevo = caso["planes"]
    assert anterior["diagnostico"]["condicion_pago"] == "solo_contado"
    assert anterior["decision"]["resultado"] == "aceptar"
    assert not anterior["vigente"]
    assert nuevo["vigente"] and nuevo["decision"] is None
    assert nuevo["diagnostico"]["intervencion"] == "contacto_diagnostico"
    pago = caso["evidencia"][-1]
    assert (pago["fecha_efectiva"], pago["fecha_registro"]) == ("2026-05-09", "2026-05-27")
    if etapa == "aprobado":
        assert anterior["tarea"] is None
        assert evento(cliente, "A", "aplicar", version=1).status_code == 409
    elif etapa == "tarea_pendiente":
        assert anterior["tarea"]["estado"] == "en_revision"
        assert evento(cliente, "A", "registrar_contacto", **contacto).status_code == 409
        assert evento(cliente, "A", "aplicar", version=1).json() == caso
    else:
        assert anterior["tarea"]["estado"] == "contacto_registrado"
        assert anterior["tarea"]["contacto"]["nota"] == contacto["nota"]
    assert evento(cliente, "A", "incorporar_hecho", hecho="pago_tardio").json() == caso
    assert sum(e["tipo"] == "churn_simulado_revision_requerida" for e in bitacora(cliente, "A")) == 1
    assert evento(cliente, "A", "aplicar", version=2).status_code == 409
    aceptar(cliente, "A", version=2)
    assert evento(cliente, "A", "aplicar", version=2).json()["planes"][1]["tarea"]["intervencion"] == "contacto_diagnostico"


def test_faltante_en_otra_bodega_y_recepcion_confirmada(cliente):
    avanzar(cliente)
    abrir(cliente, "B", "otra_bodega")
    caso = evento(cliente, "B", "investigar").json()
    assert caso["evidencia"][-1]["bodega_id"] != caso["bodega_id"]
    assert caso["planes"][0]["diagnostico"]["disponibilidad"] == "bodega_por_verificar"
    assert caso["planes"][0]["diagnostico"]["causa"] == "desconocida"
    assert evento(cliente, "B", "incorporar_hecho", hecho="recepcion_confirmada").status_code == 409

    assert cliente.post("/simulacion/reiniciar", params={"dia": "2026-05-26"}).status_code == 200
    abrir(cliente, "B")
    assert evento(cliente, "B", "investigar").json()["planes"][0]["diagnostico"]["disponibilidad"] == "faltante"
    avanzar(cliente, 2)
    caso = evento(cliente, "B", "incorporar_hecho", hecho="recepcion_confirmada").json()
    assert caso["evidencia"][-1]["unidades_disponibles"] == 10
    assert caso["planes"][-1]["diagnostico"]["disponibilidad"] == "confirmada"
    assert caso["planes"][-1]["decision"] is None


def test_cartera_indeterminada_permite_diagnostico_y_recompra_no_registra_contacto(cliente):
    avanzar(cliente)
    abrir(cliente, "C", "cartera_no_disponible")
    caso = evento(cliente, "C", "investigar").json()
    assert caso["planes"][0]["diagnostico"]["condicion_pago"] == "indeterminada"
    assert caso["planes"][0]["diagnostico"]["intervencion"] == "contacto_diagnostico"
    aceptar(cliente, "C")
    assert evento(cliente, "C", "aplicar", version=1).status_code == 200
    avanzar(cliente)
    caso = evento(cliente, "C", "incorporar_hecho", hecho="recompra").json()
    assert caso["recompra"]["atribucion"] == "no_establecida"
    assert caso["estado_episodio"] == "recompra_observada"
    assert caso["planes"][0]["tarea"]["estado"] == "pendiente"
    assert caso["planes"][0]["tarea"]["contacto"] is None
    assert evento(cliente, "C", "incorporar_hecho", hecho="recompra").json() == caso


def test_cambio_de_tramo_por_reloj_y_devolucion_del_plan(cliente):
    avanzar(cliente)
    abrir(cliente, "A")
    assert evento(cliente, "A", "investigar").status_code == 200
    aceptar(cliente, "A")
    avanzar(cliente, 15)
    assert evento(cliente, "A", "aplicar", version=1).status_code == 409
    plan = evento(cliente, "A", "investigar").json()["planes"][-1]
    assert plan["version"] == 2
    assert plan["diagnostico"]["condicion_pago"] == "despacho_bloqueado"
    assert evento(cliente, "A", "decidir", version=2, decision="devolver", motivo="Revisar el paso", **COMERCIAL).status_code == 200
    assert evento(cliente, "A", "aplicar", version=2).status_code == 409
    assert evento(cliente, "A", "investigar").json()["planes"][-1]["version"] == 3


def test_recuperar_consulta_de_cartera_conserva_el_intento_de_contacto(cliente):
    avanzar(cliente)
    abrir(cliente, "C", "cartera_no_disponible")
    assert evento(cliente, "C", "investigar").status_code == 200
    aceptar(cliente, "C")
    assert evento(cliente, "C", "aplicar", version=1).status_code == 200
    contacto = {"version": 1, "resultado": "sin_respuesta", "nota": "El cliente no respondió", **COMERCIAL}
    assert evento(cliente, "C", "registrar_contacto", **{**contacto, "rol": "cartera"}).status_code == 403
    assert evento(cliente, "C", "registrar_contacto", **contacto).status_code == 200
    avanzar(cliente)
    caso = evento(cliente, "C", "incorporar_hecho", hecho="cartera_disponible").json()
    anterior, nuevo = caso["planes"]
    assert anterior["tarea"]["contacto"]["resultado"] == "sin_respuesta"
    assert nuevo["diagnostico"]["condicion_pago"] == "sin_restriccion_por_mora"
    assert nuevo["diagnostico"]["causa"] == "desconocida"
    assert caso["estado_episodio"] == "ausencia_abierta"


def test_comercial_cierra_sin_intervencion_y_conserva_la_senal(cliente):
    avanzar(cliente)
    abrir(cliente, "A")
    assert evento(cliente, "A", "investigar").status_code == 200
    comando = {"version": 1, "decision": "cerrar_sin_intervencion", "motivo": "El margen no cubre el incentivo"}
    respuesta = evento(cliente, "A", "decidir_seguimiento", **comando, usuario="C01", rol="cartera")
    assert respuesta.status_code == 403
    cerrado = evento(cliente, "A", "decidir_seguimiento", **comando, **COMERCIAL).json()
    assert cerrado["seguimiento_comercial"]["estado"] == "cerrado_sin_intervencion"
    assert cerrado["estado_episodio"] == "ausencia_abierta"
    assert cerrado["planes"][0]["tarea"] is None
    assert evento(cliente, "A", "decidir_seguimiento", **comando, **COMERCIAL).json() == cerrado
    assert evento(cliente, "A", "aplicar", version=1).status_code == 409
    avanzar(cliente)
    pago = evento(cliente, "A", "incorporar_hecho", hecho="pago_tardio").json()
    assert pago["senal"] == cerrado["senal"]
    assert pago["seguimiento_comercial"] == cerrado["seguimiento_comercial"]
    assert len(pago["planes"]) == 1
    recompra = evento(cliente, "A", "incorporar_hecho", hecho="recompra").json()
    assert recompra["estado_episodio"] == "recompra_observada"
    assert recompra["recompra"]["atribucion"] == "no_establecida"
    assert recompra["seguimiento_comercial"] == cerrado["seguimiento_comercial"]
    assert sum(e["tipo"] == "churn_simulado_seguimiento_comercial" for e in bitacora(cliente, "A")) == 1


def test_observar_pausa_tarea_y_retomar_requiere_decision_explicita(cliente):
    avanzar(cliente)
    abrir(cliente, "C")
    assert evento(cliente, "C", "investigar").status_code == 200
    aceptar(cliente, "C")
    assert evento(cliente, "C", "aplicar", version=1).status_code == 200
    observacion = evento(cliente, "C", "decidir_seguimiento", **COMERCIAL, version=1,
                         decision="observar", motivo="Esperar la próxima fecha de compra").json()
    assert observacion["seguimiento_comercial"]["revisar_en"] == "2026-06-02"
    assert observacion["planes"][0]["tarea"]["estado"] == "suspendida"
    contacto = {"version": 1, "resultado": "respondio", "nota": "Terminó su necesidad de compra", **COMERCIAL}
    assert evento(cliente, "C", "registrar_contacto", **contacto).status_code == 409
    avanzar(cliente, 7)
    assert evento(cliente, "C", "registrar_contacto", **contacto).status_code == 409
    retoma = evento(cliente, "C", "decidir_seguimiento", **COMERCIAL, version=1,
                    decision="retomar", motivo="El cliente pidió hablar con Comercial").json()
    assert retoma["planes"][0]["tarea"]["estado"] == "pendiente"
    assert evento(cliente, "C", "registrar_contacto", **contacto).status_code == 200
    cierre = evento(cliente, "C", "decidir_seguimiento", **COMERCIAL, version=1,
                    decision="cerrar_sin_intervencion", motivo="El cliente confirma que terminó el proyecto").json()
    assert cierre["planes"][0]["tarea"]["contacto"]["nota"] == contacto["nota"]
    assert cierre["seguimiento_comercial"]["estado"] == "cerrado_sin_intervencion"
