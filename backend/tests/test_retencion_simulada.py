"""Corridas manuales de retención por la API y su bitácora."""

import pytest
from fastapi.testclient import TestClient

from datos.quiebre_simulado import instante
from plataforma.app import app

BASE = "/simulacion/retencion/caso"
OPERATIVAS = {
    "contactar_proveedor", "escalar_sobrecosto", "aprobar_sobrecosto", "rechazar_sobrecosto", "validar_ruta",
    "comprometer", "despachar", "entregar", "escalar_compromiso", "proponer_reprogramacion",
    "aceptar_reprogramacion", "rechazar_reprogramacion",
}


@pytest.fixture
def api():
    return TestClient(app)


def resultado(respuesta):
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def abrir(api, variante="normal"):
    return resultado(api.post(f"{BASE}/abrir", params={"variante": variante}))


def avanzar(api, dia, hora, minuto=0):
    return resultado(api.post(f"{BASE}/avanzar", json={"hasta": instante(dia, hora, minuto).isoformat()}))


def enviar(api, accion, rol, *, identidad=None, usuario=None, **datos):
    sufijo = "/abastecimiento" if accion in OPERATIVAS else ""
    return api.post(f"{BASE}{sufijo}/eventos", json={
        "accion": accion, "rol": rol, "usuario": usuario or f"{rol}.demo", "id_evento": identidad or accion,
        "motivo": "Constancia del ejercicio", **datos,
    })


def ok(api, accion, rol, **datos):
    return resultado(enviar(api, accion, rol, **datos))


def conflicto(api, accion, rol, codigo, **datos):
    respuesta = enviar(api, accion, rol, **datos)
    assert respuesta.status_code == 409, respuesta.text
    assert respuesta.json()["codigo"] == codigo


def bitacora(api):
    datos = resultado(api.get("/bitacora", params={"alert_id": "RETENCION-SIM-caso"}))
    assert datos["integra"]
    return datos["eventos"]


def pedido(detalle):
    return detalle["abastecimiento"]["pedidos"]["PED-01"]


def abastecer(api, variante="normal", *, aprobar=True):
    abrir(api, variante)
    ok(api, "contactar_cliente", "comercial")
    ok(api, "registrar_necesidad", "cliente")
    ok(api, "solicitar_evidencia", "comercial", area="cartera", identidad="consulta_cartera")
    ok(api, "solicitar_evidencia", "comercial", area="compras", identidad="consulta_compras")
    avanzar(api, 0, 16)
    ok(api, "contactar_proveedor", "compras")
    avanzar(api, 1, 13)
    ok(api, "escalar_sobrecosto", "compras")
    if aprobar:
        ok(api, "aprobar_sobrecosto", "gerencia")
    avanzar(api, 2, 9, 15)
    ok(api, "validar_ruta", "logistica", pedido_id="PED-01", ruta_id="ruta_original")


def preparar(api, descuento=5, pago="contado", **datos):
    return ok(api, "preparar_oferta", "comercial", descuento_pct=descuento, forma_pago=pago, **datos)


def cotizar(api, variante="normal", *, aprobar=True):
    abastecer(api, variante, aprobar=aprobar)
    preparar(api)
    avanzar(api, 2, 10, 45)
    ok(api, "emitir_cotizacion", "comercial", version=1)
    avanzar(api, 2, 11, 20)
    return ok(api, "aceptar_cotizacion", "cliente", version=1)


def test_recorrido_base_con_evidencia_por_cada_efecto(api):
    abastecer(api)
    inicio = resultado(api.get(BASE))
    assert inicio["senal"]["dias_sin_comprar"] == 22
    assert inicio["senal"]["pedidos"] == 10
    assert inicio["cartera"] == []
    assert "huellas_comandos" not in inicio and "huellas_comandos" not in inicio["abastecimiento"]
    oferta = preparar(api)
    assert oferta["ofertas"][0]["total_con_iva_cop"] == 226_100
    conflicto(api, "emitir_cotizacion", "comercial", "cartera_pendiente", version=1)
    avanzar(api, 2, 10, 45)
    enviada = ok(api, "emitir_cotizacion", "comercial", version=1)
    assert enviada["etapa"] == "cotizacion_enviada"
    evidencia = enviada["ofertas"][0]["evidencia_emision"]
    assert evidencia["evaluacion"]["dias_vencidos"] == 44
    assert evidencia["evaluacion"]["condicion"] == "solo_contado"
    conflicto(api, "confirmar_pedido", "comercial", "sin_aceptacion_vigente", version=1)
    conflicto(api, "comprometer", "comercial", "operacion_fuera_de_alcance", pedido_id="PED-01")
    avanzar(api, 2, 11, 20)
    aceptada = ok(api, "aceptar_cotizacion", "cliente", version=1)
    assert aceptada["etapa"] == "cotizacion_aceptada" and pedido(aceptada)["asignadas"] == 0
    avanzar(api, 2, 11, 30)
    confirmada = ok(api, "confirmar_pedido", "comercial", version=1)
    assert pedido(confirmada)["asignadas"] == 20 and confirmada["abastecimiento"]["saldo_asignable"]["A"] == 0
    assert ok(api, "confirmar_pedido", "comercial", version=1) == confirmada
    assert enviar(api, "confirmar_pedido", "comercial", version=2).json()["codigo"] == "identidad_en_conflicto"
    conflicto(api, "registrar_recompra", "comercial", "recompra_no_acreditada", pedido_id="PED-01", referencia="H-1")
    avanzar(api, 2, 14)
    assert ok(api, "despachar", "logistica", pedido_id="PED-01")["etapa"] == "despachado"
    avanzar(api, 3, 10)
    entrega = ok(api, "entregar", "logistica", pedido_id="PED-01")
    assert entrega["resultado_entrega_original"] == "cumplida" and entrega["estado_episodio"] == "abierto"
    recompra = ok(api, "registrar_recompra", "comercial", pedido_id="PED-01", referencia="H-1")
    assert recompra["estado_episodio"] == "cerrado_por_recompra"
    assert recompra["recompra"]["atribucion"] == "no_establecida"
    eventos = bitacora(api)
    assert sum(e["tipo"] == "retencion_abastecimiento_comprometer" for e in eventos) == 1
    assert sum(e["tipo"] == "retencion_simulada_confirmar_pedido" for e in eventos) == 1
    assert [e["datos"]["destinatario"] for e in eventos
            if e["tipo"] == "retencion_simulada_solicitar_evidencia"] == ["cartera", "compras"]


def test_observar_y_retomar_tras_una_solicitud_entrante(api):
    abrir(api, "observar_retomar")
    observada = ok(api, "observar", "comercial")
    assert observada["revisar_en"] == instante(7, 9).isoformat()
    conflicto(api, "retomar", "comercial", "revision_aun_no_disponible")
    conflicto(api, "contactar_cliente", "comercial", "seguimiento_no_activo")
    entrante = avanzar(api, 1, 10)
    assert entrante["necesidad_conocida_en"] and entrante["etapa"] == "en_observacion"
    assert ok(api, "retomar", "comercial")["etapa"] == "oferta_en_preparacion"
    avanzar(api, 1, 13)
    assert ok(api, "escalar_sobrecosto", "compras")["abastecimiento"]["oferta_alterno"]["estado"] == "escalada"


def test_plazo_de_revision_no_reanuda_y_cierre_conserva_la_senal(api):
    abrir(api)
    ok(api, "observar", "comercial")
    assert avanzar(api, 7, 9)["seguimiento"] == "en_observacion"
    ok(api, "retomar", "comercial")
    cierre = ok(api, "cerrar_seguimiento", "comercial")
    assert cierre["seguimiento"] == "cerrado" and cierre["estado_episodio"] == "abierto"
    recompra = ok(api, "registrar_recompra", "comercial", pedido_id="COMPRA-OTRO-CANAL", referencia="H-2")
    assert recompra["estado_episodio"] == "cerrado_por_recompra" and not recompra["contacto_en"]


@pytest.mark.parametrize("variante,minuto", [("pago_tardio", 40), ("pago_fuera_de_ventana", 5)])
def test_pago_tardio_preserva_lo_conocido_y_los_plazos(api, variante, minuto):
    cotizar(api, variante)
    estado = avanzar(api, 2, 11 if variante == "pago_tardio" else 12, minuto)
    assert estado["pago_informado_en"] == instante(2, 9, 45).isoformat()
    assert estado["cartera"][-1]["efectiva_en"] == "2026-07-13"
    assert estado["cartera"][-1]["evaluacion"]["saldo_abierto_cop"] == 0
    assert estado["ofertas"][0]["evidencia_emision"]["evaluacion"]["saldo_abierto_cop"] == 240_000
    if variante == "pago_tardio":
        final = ok(api, "confirmar_pedido", "comercial", version=1)
        assert final["ofertas"][0]["evidencia_confirmacion"]["referencia"] == "PAGO-RET-01"
    else:
        conflicto(api, "confirmar_pedido", "comercial", "sin_aceptacion_vigente", version=1)
        assert not pedido(estado)["compromisos"]


@pytest.mark.parametrize("variante", ["stock_antes", "stock_despues"])
def test_correccion_de_stock_a_ambos_lados_del_compromiso(api, variante):
    cotizar(api, variante)
    if variante == "stock_antes":
        corregida = avanzar(api, 2, 11, 25)
        assert corregida["etapa"] == "en_revision" and corregida["abastecimiento"]["saldo_asignable"]["A"] == 18
        conflicto(api, "confirmar_pedido", "comercial", "saldo_insuficiente", version=1)
        assert not pedido(corregida)["compromisos"]
    else:
        avanzar(api, 2, 11, 30)
        ok(api, "confirmar_pedido", "comercial", version=1)
        corregida = avanzar(api, 2, 11, 35)
        assert corregida["etapa"] == "compromiso_en_revision"
        assert pedido(corregida)["asignadas"] == 20 and len(pedido(corregida)["compromisos"]) == 1
        avanzar(api, 2, 14)
        conflicto(api, "despachar", "logistica", "sin_compromiso_vigente", pedido_id="PED-01")
    assert corregida["ofertas"][0]["aceptada_en"] is not None


def test_revision_tardia_y_envio_observado_conservan_la_version_y_la_hora(api):
    abastecer(api, "revision_tardia")
    oferta = preparar(api, descuento=11)
    assert oferta["descuento_solicitado_pct"] == 11
    ok(api, "solicitar_revision", "comercial", version=1)
    avanzar(api, 2, 10, 45)
    conflicto(api, "resolver_revision", "supervisor_comercial", "supervisor_no_disponible",
              version=1, decision="autorizar")
    conflicto(api, "emitir_cotizacion", "comercial", "cotizacion_no_autorizada", version=1)
    avanzar(api, 2, 11, 5)
    ok(api, "resolver_revision", "supervisor_comercial", version=1, decision="autorizar")
    conflicto(api, "emitir_cotizacion", "comercial", "emision_fuera_de_ventana", version=1)
    observada = ok(api, "registrar_envio_observado", "comercial", version=1, enviado_en=instante(2, 10, 50).isoformat())
    assert observada["ofertas"][0]["incidencia_emision"]
    tratada = ok(api, "tratar_envio_observado", "supervisor_comercial", version=1, decision="contactar")
    assert tratada["ofertas"][0]["enviada_en"] == instante(2, 10, 50).isoformat()
    assert tratada["ofertas"][0]["tratamiento_envio"] == "contactar"


def test_mora_60_61_con_pago_y_levantamiento_separados(api):
    estado = cotizar(api, "mora_61")
    assert [c["evaluacion"]["dias_vencidos"] for c in estado["cartera"][:2]] == [60, 61]
    assert [c["evaluacion"]["condicion"] for c in estado["cartera"][:2]] == ["solo_contado", "despacho_bloqueado"]
    ok(api, "escalar_bloqueo", "cartera")
    ok(api, "acusar_escalamiento", "direccion_financiera", escalamiento_id="escalar_bloqueo")
    conflicto(api, "levantar_bloqueo", "direccion_financiera", "bloqueo_no_resuelto")
    avanzar(api, 2, 11, 35)
    conflicto(api, "confirmar_pedido", "comercial", "revision_despacho", version=1)
    assert enviar(api, "levantar_bloqueo", "comercial").status_code == 403
    desbloqueada = ok(api, "levantar_bloqueo", "direccion_financiera")
    assert desbloqueada["cartera"][-1]["evaluacion"]["saldo_abierto_cop"] == 0
    assert desbloqueada["bloqueo_levantado_en"] is not None
    assert ok(api, "confirmar_pedido", "comercial", version=1)["etapa"] == "pedido_comprometido"


@pytest.mark.parametrize("acepta", [True, False])
def test_ruta_perdida_y_respuesta_identificada_del_cliente(api, acepta):
    cotizar(api, "ruta_perdida")
    avanzar(api, 2, 11, 30)
    ok(api, "confirmar_pedido", "comercial", version=1)
    perdida = avanzar(api, 2, 12, 30)
    assert perdida["etapa"] == "compromiso_en_revision"
    ok(api, "escalar_compromiso", "comercial", pedido_id="PED-01")
    ok(api, "actualizar_cliente", "comercial")
    avanzar(api, 3, 13)
    ok(api, "validar_ruta", "logistica", pedido_id="PED-01", ruta_id="ruta_recuperacion", identidad="ruta_nueva")
    ok(api, "proponer_reprogramacion", "comercial", pedido_id="PED-01")
    accion = "aceptar_reprogramacion" if acepta else "rechazar_reprogramacion"
    conflicto(api, accion, "cliente", "propuesta_no_vigente", pedido_id="PED-01", propuesta_id="otra")
    respuesta = ok(api, accion, "cliente", pedido_id="PED-01", propuesta_id="proponer_reprogramacion")
    assert respuesta["resultado_entrega_original"] == "incumplida"
    assert len(pedido(respuesta)["compromisos"]) == (2 if acepta else 1)
    if acepta:
        avanzar(api, 3, 16)
        ok(api, "despachar", "logistica", pedido_id="PED-01")
        avanzar(api, 4, 10)
        entrega = ok(api, "entregar", "logistica", pedido_id="PED-01")
        assert pedido(entrega)["entrega_a_tiempo"] is False
    else:
        assert respuesta["etapa"] == "compromiso_en_revision"


def test_cartera_no_responde_escalamiento_y_reprogramacion_sin_compromiso_previo(api):
    abastecer(api, "cartera_sin_respuesta", aprobar=False)
    preparar(api)
    avanzar(api, 2, 10, 15)
    ok(api, "escalar_cartera", "comercial")
    assert enviar(api, "acusar_escalamiento", "comercial", escalamiento_id="escalar_cartera").status_code == 403
    acuse = ok(api, "acusar_escalamiento", "cartera", escalamiento_id="escalar_cartera")
    assert acuse["cartera"] == [] and acuse["escalamientos"]["escalar_cartera"]["acusado_en"]
    conflicto(api, "emitir_cotizacion", "comercial", "cartera_pendiente", version=1)
    ok(api, "actualizar_cliente", "comercial")
    estado = avanzar(api, 2, 12, 5)
    assert estado["cartera"] and estado["abastecimiento"]["oferta_alterno"]["estado"] == "vencida"
    assert "REC-ALT-01" not in estado["abastecimiento"]["recepciones"]
    conflicto(api, "emitir_cotizacion", "comercial", "emision_fuera_de_ventana", version=1)
    ok(api, "acordar_ventana", "cliente")
    preparar(api, version_anterior=1, identidad="preparar_v2")
    conflicto(api, "emitir_cotizacion", "comercial", "version_obsoleta", version=1)
    avanzar(api, 3, 13)
    ok(api, "validar_ruta", "logistica", pedido_id="PED-01", ruta_id="ruta_recuperacion", identidad="ruta_nueva")
    ok(api, "emitir_cotizacion", "comercial", version=2)
    ok(api, "aceptar_cotizacion", "cliente", version=2)
    recuperada = ok(api, "confirmar_pedido", "comercial", version=2)
    assert pedido(recuperada)["compromisos"][0]["entrega_prevista"] == instante(4, 10).isoformat()
    assert recuperada["ofertas"][0]["sustituida_en"] and recuperada["resultado_entrega_original"] == "sin_compromiso"


def test_ventana_reemplazada_inhabilita_la_aceptacion_previa_antes_del_cierre(api):
    cotizar(api)
    cambio = ok(api, "acordar_ventana", "cliente")
    assert cambio["ofertas"][0]["aceptada_en"]
    assert cambio["etapa"] == "oferta_en_preparacion"
    conflicto(api, "confirmar_pedido", "comercial", "ventana_obsoleta", version=1)
    assert not pedido(resultado(api.get(BASE)))["compromisos"]


def test_observar_despues_de_perder_la_ventana_permite_revisar_siete_dias_despues(api):
    abrir(api)
    avanzar(api, 2, 12)
    observada = ok(api, "observar", "comercial")
    assert observada["revisar_en"] == instante(9, 12).isoformat()
    assert avanzar(api, 9, 12)["seguimiento"] == "en_observacion"
    assert ok(api, "retomar", "comercial")["seguimiento"] == "activo"
