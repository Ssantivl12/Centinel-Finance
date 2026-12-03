"""Comprueba el pedido, la mora y el seguimiento de pago por la API pública."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from plataforma.app import app

CASO = "/simulacion/cartera/C1"
COMERCIAL = {"rol": "comercial", "usuario": "V01"}
CARTERA = {"rol": "cartera", "usuario": "C01"}
DIRECCION = {"rol": "direccion_financiera", "usuario": "DF01"}


@pytest.fixture
def api():
    api = TestClient(app)
    assert api.post("/simulacion/reiniciar", params={"dia": "2026-05-10"}).status_code == 200
    assert api.post(f"{CASO}/abrir").status_code == 200
    return api


def evento(api, accion, actor=COMERCIAL, **datos):
    return api.post(f"{CASO}/eventos", json={"accion": accion, **actor, **datos})


def guardar(api, accion, actor=COMERCIAL, **datos):
    respuesta = evento(api, accion, actor, **datos)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def avanzar(api, dias):
    respuesta = api.post("/simulacion/avanzar", params={"dias": dias})
    assert respuesta.status_code == 200, respuesta.text
    return api.get(CASO).json()


def preparar(api, forma="credito", importe=120_000, **campos):
    terminos = {"importe_con_iva_cop": importe, "forma_pago": forma}
    if campos.pop("aceptado", False):
        terminos["constancia_contado"] = "Cliente acepta términos de contado en la simulación"
    return guardar(api, "preparar", terminos=terminos, **campos)


def confirmar(api, ident, version=1):
    return guardar(api, "confirmar", version=version, intento_id=ident)["resultado_intento"]


def datos_pago(efectiva, importe=240_000, factura="FACTURA-SIM-A", ident="PAGO-A"):
    return {"pago_id": ident, "factura_id": factura, "importe_cop": importe, "fecha_efectiva": efectiva}


def factura(api, ident, emision, vencimiento):
    return guardar(api, "registrar_factura", CARTERA, factura={
        "factura_id": ident, "importe_cop": 100_000, "emision": emision, "vencimiento": vencimiento,
    })


def bitacora(api):
    evidencia = api.get("/bitacora", params={"alert_id": "CARTERA-SIM-C1"}).json()
    assert evidencia["integra"]
    return [e["tipo"] for e in evidencia["eventos"]]


def test_pedido_confirmado_al_dia_30_conserva_el_compromiso(api):
    preparar(api)
    intento = confirmar(api, "I1")
    assert intento["resultado"] == "confirmado"
    assert intento["exposicion_cop"] == 360_000
    assert intento["evaluacion"]["dias_vencidos"] == 30
    dia_31 = avanzar(api, 1)
    assert dia_31["condicion_actual"]["condicion"] == "solo_contado"
    assert dia_31["caso"]["pedido"]["confirmado"] == intento
    assert confirmar(api, "I1") == intento
    assert evento(api, "confirmar", version=1, intento_id="otro").status_code == 409
    assert bitacora(api).count("cartera_simulada_intento_confirmar") == 1


def test_solo_contado_requiere_version_y_constancia(api):
    preparar(api)
    avanzar(api, 1)
    intento = confirmar(api, "I1")
    assert intento["resultado"] == "solo_contado"
    assert intento["evaluacion"]["dias_vencidos"] == 31
    assert api.get(CASO).json()["caso"]["pedido"]["confirmado"] is None
    preparar(api, "contado", version=1)
    assert confirmar(api, "I2", version=2)["resultado"] == "aceptacion_contado_pendiente"
    preparar(api, "contado", version=2, aceptado=True)
    assert evento(api, "confirmar", version=2, intento_id="viejo").status_code == 409
    assert confirmar(api, "I3", version=3)["resultado"] == "confirmado"


@pytest.mark.parametrize(("importe", "condicion"), [(260_000, "confirmado"), (260_001, "cupo_excedido")])
def test_cupo_en_el_limite(api, importe, condicion):
    preparar(api, importe=importe)
    assert confirmar(api, "cupo")["resultado"] == condicion


@pytest.mark.parametrize(("importe", "saldo", "condicion"), [
    (100_000, 140_000, "solo_contado"), (240_000, 0, "sin_restriccion_por_mora"),
])
def test_pago_tardio_separa_evidencia_conocida_y_reconstruida(api, importe, saldo, condicion):
    preparar(api)
    avanzar(api, 1)
    bloqueado = confirmar(api, "I1")
    avanzar(api, 16)
    pago = datos_pago("2026-05-09", importe)
    informado = guardar(api, "informar_pago", pago=pago)
    assert informado["condicion_actual"]["saldo_vencido_cop"] == 240_000
    assert evento(api, "verificar_pago", pago=pago).status_code == 403
    verificado = guardar(api, "verificar_pago", CARTERA, pago=pago)
    assert verificado["condicion_actual"]["saldo_vencido_cop"] == saldo
    assert verificado["condicion_actual"]["condicion"] == condicion
    episodio = verificado["caso"]["episodios"][0]
    assert episodio["estado"] == ("mora_activa" if saldo else "rectificado")
    assert episodio["max_dias_observados"] == 47
    assert confirmar(api, "I1") == bloqueado
    assert confirmar(api, "I2")["resultado"] == ("solo_contado" if saldo else "confirmado")
    ruta = f"{CASO}/condicion"
    conocida = api.get(ruta, params={"corte": "2026-05-11", "conocido_en": "2026-05-11"}).json()
    reconstruida = api.get(ruta, params={"corte": "2026-05-11", "conocido_en": "2026-05-27"}).json()
    assert conocida["saldo_vencido_cop"] == 240_000
    assert reconstruida["saldo_vencido_cop"] == saldo
    guardar(api, "verificar_pago", CARTERA, pago=pago)
    assert evento(api, "verificar_pago", CARTERA, pago={**pago, "importe_cop": 5}).status_code == 409
    assert bitacora(api).count("cartera_simulada_verificar_pago") == 1


def test_fuente_indisponible_deja_el_pedido_en_preparacion(api):
    preparar(api)
    guardar(api, "registrar_fuente", CARTERA, disponible=False, motivo="Corte de la fuente")
    assert confirmar(api, "I1")["resultado"] == "indeterminado"
    assert api.get(CASO).json()["caso"]["pedido"]["confirmado"] is None
    guardar(api, "registrar_fuente", CARTERA, disponible=True, motivo="Consulta recuperada")
    assert confirmar(api, "I2")["resultado"] == "confirmado"


def test_bloqueo_a_61_y_pago_de_la_factura_mas_antigua(api):
    preparar(api)
    factura(api, "F2", "2026-04-06", "2026-05-06")
    dia_60 = avanzar(api, 30)
    assert dia_60["condicion_actual"]["dias_vencidos"] == 60
    assert not dia_60["bloqueo_aplicado"]
    dia_61 = avanzar(api, 1)
    assert dia_61["condicion_actual"]["dias_vencidos"] == 61
    assert dia_61["bloqueo_aplicado"]
    assert evento(api, "levantar_bloqueo", DIRECCION, motivo="Aún hay mora mayor de 60 días").status_code == 409
    reducido = guardar(api, "verificar_pago", CARTERA, pago=datos_pago("2026-06-10"))
    assert reducido["condicion_actual"]["dias_vencidos"] == 35
    assert reducido["condicion_actual"]["condicion"] == "solo_contado"
    assert reducido["caso"]["episodios"][0]["estado"] == "mora_activa"
    assert confirmar(api, "I1")["resultado"] == "revision_despacho"
    assert evento(api, "levantar_bloqueo", CARTERA, motivo="Fuera de su autoridad").status_code == 403
    sin_bloqueo = guardar(api, "levantar_bloqueo", DIRECCION, motivo="Desapareció el fundamento de más de 60 días")
    assert not sin_bloqueo["bloqueo_aplicado"]
    assert confirmar(api, "I2")["resultado"] == "solo_contado"
    pagada = guardar(api, "verificar_pago", CARTERA, pago=datos_pago("2026-06-10", 100_000, "F2", "PAGO-F2"))
    assert pagada["caso"]["episodios"][0]["max_dias_observados"] == 61
    assert pagada["caso"]["episodios"][0]["estado"] == "en_observacion"


def liquidar_mora(api):
    avanzar(api, 10)
    resultado = guardar(api, "verificar_pago", CARTERA, pago=datos_pago("2026-05-20"))
    assert resultado["caso"]["episodios"][0]["estado"] == "en_observacion"
    assert resultado["condicion_actual"]["saldo_vencido_cop"] == 0
    return resultado


def test_liquidar_en_el_tramo_mas_alto_inicia_observacion_y_conserva_bloqueo(api):
    avanzar(api, 31)
    pago = datos_pago("2026-06-10")
    pagada = guardar(api, "verificar_pago", CARTERA, pago=pago)
    assert pagada["condicion_actual"]["condicion"] == "sin_restriccion_por_mora"
    assert pagada["bloqueo_aplicado"]
    episodio = pagada["caso"]["episodios"][0]
    assert episodio["estado"] == "en_observacion" and episodio["max_dias_observados"] == 61
    assert guardar(api, "verificar_pago", CARTERA, pago=pago) == pagada
    assert bitacora(api).count("cartera_simulada_observacion_iniciada") == 1


@pytest.mark.parametrize("dias_pago", [15, 16])
def test_tendencia_estricta_y_regularizacion_con_dos_facturas_puntuales(api, dias_pago):
    liquidar_mora(api)
    for ident, emision, vencimiento in (("F2", "2026-05-20", "2026-06-19"), ("F3", "2026-05-20", "2026-06-19")):
        factura(api, ident, emision, vencimiento)
    avanzar(api, dias_pago)
    pago_en = str(date(2026, 5, 20) + timedelta(days=dias_pago))
    guardar(api, "verificar_pago", CARTERA, pago=datos_pago(pago_en, 100_000, "F2", "PAGO-F2"))
    resultado = guardar(api, "verificar_pago", CARTERA, pago=datos_pago(pago_en, 100_000, "F3", "PAGO-F3"))
    episodio = resultado["caso"]["episodios"][0]
    assert episodio["estado"] == "en_observacion"
    assert episodio["facturas_puntuales"] == ["F2", "F3"]
    if dias_pago == 16:
        assert len(episodio["avisos"]) == 1
        aviso = episodio["avisos"][0]
        assert (aviso["tipo"], aviso["promedio_base_dias"], aviso["promedio_reciente_dias"]) == (
            "pago_mas_lento", 10, 16,
        )
    else:
        assert episodio["avisos"] == []
    regularizado = avanzar(api, 30 - dias_pago)["caso"]["episodios"][0]
    assert regularizado["estado"] == "regularizado"
    assert len(regularizado["avisos"]) == (dias_pago == 16)
    assert regularizado["max_dias_observados"] == 40
    if dias_pago == 16:
        revision = {"episodio": 1, "ciclo": 1, "resultado": "cambio_confirmado", "motivo": "Plazos comparables"}
        assert evento(api, "revisar_aviso_pago", **revision).status_code == 403
        revisado = guardar(api, "revisar_aviso_pago", CARTERA, **revision)
        assert revisado["caso"]["episodios"][0]["avisos"][0]["revision"]["resultado"] == "cambio_confirmado"
        assert revisado["caso"]["episodios"][0]["estado"] == "regularizado"
        assert revisado["condicion_actual"]["condicion"] == "sin_restriccion_por_mora"


def test_observacion_insuficiente_genera_un_aviso_y_permite_archivar(api):
    liquidar_mora(api)
    assert avanzar(api, 30)["caso"]["episodios"][0]["avisos"] == []
    episodio = avanzar(api, 30)["caso"]["episodios"][0]
    assert episodio["estado"] == "en_observacion"
    assert [a["tipo"] for a in episodio["avisos"]] == ["evidencia_insuficiente_60_dias"]
    guardado = guardar(api, "revisar_observacion", CARTERA, decision="continuar", motivo="Próximo vencimiento")
    assert guardado["caso"]["episodios"][0]["revision"]["decision"] == "continuar"
    assert avanzar(api, 5)["caso"]["episodios"][0]["avisos"] == episodio["avisos"]
    cierre = guardar(api, "revisar_observacion", CARTERA, decision="archivar_sin_evidencia", motivo="Sin compras nuevas")
    assert cierre["caso"]["episodios"][0]["estado"] == "cerrado_sin_evidencia"
    assert bitacora(api).count("cartera_simulada_aviso") == 1


def test_recaida_reutiliza_el_expediente_y_reinicia_la_observacion(api):
    liquidar_mora(api)
    factura(api, "F2", "2026-05-10", "2026-05-22")
    recaida = avanzar(api, 3)
    episodio, = recaida["caso"]["episodios"]
    assert episodio["estado"] == "mora_activa"
    assert recaida["condicion_actual"]["condicion"] == "sin_restriccion_por_mora"
    pago = datos_pago("2026-05-23", 100_000, "F2", "PAGO-F2")
    saneada = guardar(api, "verificar_pago", CARTERA, pago=pago)
    episodio, = saneada["caso"]["episodios"]
    assert episodio["estado"] == "en_observacion"
    assert episodio["ciclo_observacion"] == 2 and episodio["observacion_desde"] == "2026-05-23"
