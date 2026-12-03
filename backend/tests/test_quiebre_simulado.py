"""Recorridos operativos de quiebre por los puntos de entrada de Swagger."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from datos.quiebre_simulado import instante
from plataforma.app import app

BASE = "/simulacion/quiebre"


@pytest.fixture
def cliente():
    return TestClient(app)


def abrir(cliente, caso="demo", variante="normal"):
    respuesta = cliente.post(f"{BASE}/{caso}/abrir", params={"variante": variante})
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def avanzar(cliente, dia, hora, minuto=0, caso="demo"):
    respuesta = cliente.post(f"{BASE}/{caso}/avanzar", json={"hasta": instante(dia, hora, minuto).isoformat()})
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def evento(cliente, accion, rol, *, identidad=None, caso="demo", **datos):
    return cliente.post(f"{BASE}/{caso}/eventos", json={
        "accion": accion, "id_evento": identidad or accion, "rol": rol, "usuario": f"{rol}.demo",
        "motivo": "Constancia del escenario de prueba", **datos,
    })


def ok(cliente, accion, rol, **datos):
    respuesta = evento(cliente, accion, rol, **datos)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def detalle(cliente, caso="demo"):
    return cliente.get(f"{BASE}/{caso}").json()


def bitacora(cliente, caso="demo"):
    resultado = cliente.get("/bitacora", params={"alert_id": f"QUIEBRE-SIM-{caso}"}).json()
    assert resultado["integra"]
    return resultado["eventos"]


def preparar_oferta(cliente, **datos):
    ok(cliente, "contactar_proveedor", "compras", **datos)
    avanzar(cliente, 1, 13, **datos)
    return ok(cliente, "escalar_sobrecosto", "compras", **datos)


def validar(cliente, pedido="PED-01", ruta="ruta_original", **datos):
    return ok(cliente, "validar_ruta", "logistica", pedido_id=pedido, ruta_id=ruta,
              identidad=f"validar_{pedido}_{ruta}", **datos)


def test_entrega_a_tiempo_y_stock_compartido(cliente):
    inicio = abrir(cliente)
    assert inicio["saldo_oc"] == 40 and inicio["estado_oc"] == "retrasada"
    assert inicio["politica_version"] == 3 and len(inicio["politica_ids"]) == 2
    assert "huellas_comandos" not in inicio
    ok(cliente, "avisar_cliente", "comercial", pedido_id="PED-01")
    escalado = preparar_oferta(cliente)
    assert escalado["saldo_asignable"] == {"A": 12, "B": 8}
    assert escalado["avisos_duplicados"] == 1 and len(escalado["recepciones"]) == 2
    assert escalado["saldo_oc"] == 28 and escalado["sigue_retrasada"]
    assert escalado["recepciones"]["REC-A-01"]["fecha_efectiva"] < escalado["recepciones"]["REC-A-01"]["fecha_registro"]
    assert escalado["oferta_alterno"]["estado"] == "escalada"
    ok(cliente, "escalar_bodega", "compras")
    assert evento(cliente, "aprobar_sobrecosto", "compras").status_code == 403
    aprobada = ok(cliente, "aprobar_sobrecosto", "gerencia")
    assert aprobada["origen_alterno_oc_id"] == "OC-ALT-01"
    assert "REC-ALT-01" not in aprobada["recepciones"] and aprobada["saldo_asignable"]["A"] == 12
    validar(cliente)
    assert evento(cliente, "comprometer", "comercial", pedido_id="PED-01").status_code == 409

    momento = avanzar(cliente, 2, 9, 15)
    alterna = momento["recepciones"]["REC-ALT-01"]
    assert (alterna["recibidas"], alterna["habilitadas"]) == (10, 8)
    assert momento["saldo_asignable"]["A"] == 20
    validar(cliente, "PED-02")
    prioridad = evento(cliente, "comprometer", "comercial", pedido_id="PED-02", identidad="compromiso-2")
    assert prioridad.status_code == 409 and prioridad.json()["codigo"] == "pedido_con_prioridad"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futuros = [
            pool.submit(evento, cliente, "comprometer", "comercial", pedido_id=pedido, identidad=identidad)
            for pedido, identidad in (("PED-01", "compromiso-1"), ("PED-02", "compromiso-2"))
        ]
        assert [f.result().status_code for f in futuros] == [200, 409]
    vigente = detalle(cliente)
    assert vigente["pedidos"]["PED-01"]["asignadas"] == 20 and vigente["saldo_asignable"]["A"] == 0
    assert vigente["pedidos"]["PED-02"]["estado"] == "en_seguimiento"
    assert ok(cliente, "comprometer", "comercial", pedido_id="PED-01", identidad="compromiso-1") == vigente
    assert evento(cliente, "comprometer", "comercial", pedido_id="PED-02", identidad="compromiso-1").status_code == 409

    avanzar(cliente, 2, 14)
    despachado = ok(cliente, "despachar", "logistica", pedido_id="PED-01")
    assert despachado["pedidos"]["PED-01"]["estado"] == "despachado"
    assert despachado["pedidos"]["PED-01"]["asignadas"] == 0 and despachado["saldo_habilitado"]["A"] == 0
    assert despachado["pedidos"]["PED-01"]["entrega_en"] is None
    avanzar(cliente, 3, 10)
    fin = ok(cliente, "entregar", "logistica", pedido_id="PED-01")
    assert fin == detalle(cliente)
    assert fin["pedidos"]["PED-01"]["entrega_a_tiempo"] and fin["saldo_oc"] == 28
    assert avanzar(cliente, 3, 13)["saldo_oc"] == 20

    eventos = bitacora(cliente)
    tipos = [e["tipo"] for e in eventos]
    for tipo in ("contactar_proveedor", "aviso_duplicado", "escalar_sobrecosto", "aprobar_sobrecosto",
                 "comprometer", "despachar", "entregar"):
        assert tipos.count(f"quiebre_simulado_{tipo}") == 1
    contacto = next(e for e in eventos if e["tipo"] == "quiebre_simulado_contactar_proveedor")
    assert contacto["datos"]["mismo_dia"] and contacto["datos"]["rol"] == "compras"


@pytest.mark.parametrize("decidir", [True, False], ids=["rechazo", "vencimiento"])
def test_sin_autorizacion_el_alterno_no_llega_y_el_pedido_se_reprograma(cliente, decidir):
    abrir(cliente)
    preparar_oferta(cliente)
    if decidir:
        ok(cliente, "rechazar_sobrecosto", "gerencia")
    limite = avanzar(cliente, 1, 15)
    assert limite["oferta_alterno"]["estado"] == ("rechazada" if decidir else "vencida")
    assert evento(cliente, "aprobar_sobrecosto", "gerencia").status_code == 409
    corte = avanzar(cliente, 2, 12)
    assert corte["saldo_asignable"] == {"A": 12, "B": 8} and corte["origen_alterno_oc_id"] is None
    assert "REC-ALT-01" not in corte["recepciones"]
    assert evento(cliente, "validar_ruta", "logistica", pedido_id="PED-01", ruta_id="ruta_original").status_code == 409
    ok(cliente, "escalar_compromiso", "comercial", pedido_id="PED-01")
    ok(cliente, "avisar_cliente", "comercial", pedido_id="PED-01")
    traslado = avanzar(cliente, 3, 13)
    assert traslado["saldo_asignable"] == {"A": 20, "B": 0} and traslado["saldo_oc"] == 20
    validar(cliente, ruta="ruta_recuperacion")
    assert evento(cliente, "comprometer", "comercial", pedido_id="PED-01").status_code == 409
    ok(cliente, "proponer_reprogramacion", "comercial", pedido_id="PED-01")
    ok(cliente, "aceptar_reprogramacion", "cliente", pedido_id="PED-01", propuesta_id="proponer_reprogramacion")
    avanzar(cliente, 3, 16)
    ok(cliente, "despachar", "logistica", pedido_id="PED-01")
    avanzar(cliente, 4, 10)
    final = ok(cliente, "entregar", "logistica", pedido_id="PED-01")
    assert final["pedidos"]["PED-01"]["entrega_a_tiempo"] is False


def test_perdida_de_ventana_preserva_compromiso_y_respuesta_del_cliente(cliente):
    abrir(cliente, variante="perdida_ventana")
    preparar_oferta(cliente)
    ok(cliente, "aprobar_sobrecosto", "gerencia")
    avanzar(cliente, 2, 9, 15)
    validar(cliente)
    inicial = ok(cliente, "comprometer", "comercial", pedido_id="PED-01")["pedidos"]["PED-01"]["compromisos"][0]
    despues = avanzar(cliente, 2, 14)
    pedido = despues["pedidos"]["PED-01"]
    assert pedido["estado"] == "en_revision" and pedido["compromisos"] == [inicial]
    assert pedido["asignadas"] == 20 and despues["saldo_asignable"]["A"] == 0
    assert evento(cliente, "despachar", "logistica", pedido_id="PED-01").status_code == 409
    ok(cliente, "escalar_compromiso", "comercial", pedido_id="PED-01")
    avanzar(cliente, 3, 13)
    validar(cliente, ruta="ruta_recuperacion")
    ok(cliente, "proponer_reprogramacion", "comercial", pedido_id="PED-01")
    assert evento(cliente, "aceptar_reprogramacion", "cliente", pedido_id="PED-01",
                  propuesta_id="borrador-viejo").status_code == 409
    rechazo = ok(cliente, "rechazar_reprogramacion", "cliente", pedido_id="PED-01",
                 propuesta_id="proponer_reprogramacion")
    assert rechazo["pedidos"]["PED-01"]["compromisos"] == [inicial]
    ok(cliente, "proponer_reprogramacion", "comercial", pedido_id="PED-01", identidad="propuesta-nueva")
    nuevo = ok(cliente, "aceptar_reprogramacion", "cliente", pedido_id="PED-01", propuesta_id="propuesta-nueva")
    pedido = nuevo["pedidos"]["PED-01"]
    assert pedido["asignadas"] == 20 and pedido["compromisos"][0] == inicial
    assert pedido["compromisos"][1]["aceptado_por"] == "cliente.demo"
    assert nuevo["saldo_asignable"]["A"] == 8
    avanzar(cliente, 3, 16)
    ok(cliente, "despachar", "logistica", pedido_id="PED-01")
    incidencia = ok(cliente, "registrar_incidencia_entrega", "logistica", pedido_id="PED-01")
    assert incidencia["pedidos"]["PED-01"]["estado"] == "incidencia_entrega"
    avanzar(cliente, 4, 10)
    assert ok(cliente, "entregar", "logistica", pedido_id="PED-01")["pedidos"]["PED-01"]["entrega_a_tiempo"] is False


def test_correccion_revalida_saldo_y_conserva_compromiso(cliente):
    abrir(cliente)
    preparar_oferta(cliente)
    ok(cliente, "aprobar_sobrecosto", "gerencia")
    avanzar(cliente, 2, 9)
    validar(cliente)
    ok(cliente, "corregir_recepcion", "bodega", recepcion_id="REC-ALT-01", habilitadas=6, identidad="corregir-antes")
    assert evento(cliente, "comprometer", "comercial", pedido_id="PED-01").status_code == 409
    ok(cliente, "corregir_recepcion", "bodega", recepcion_id="REC-ALT-01", habilitadas=8, identidad="reponer")
    ok(cliente, "comprometer", "comercial", pedido_id="PED-01")
    revision = ok(cliente, "corregir_recepcion", "bodega", recepcion_id="REC-ALT-01",
                  habilitadas=6, identidad="corregir-despues")
    pedido = revision["pedidos"]["PED-01"]
    assert pedido["estado"] == "en_revision" and pedido["compromisos"][0]["cantidad"] == 20
    assert pedido["asignadas"] == 20 and revision["saldo_asignable"]["A"] == 0
    assert revision["saldo_habilitado"]["A"] == 18
    assert len([e for e in bitacora(cliente) if e["tipo"] == "quiebre_simulado_compromiso_en_revision"]) == 1


def test_relojes_aislados_y_hechos_visibles_al_registrarse(cliente):
    abrir(cliente)
    inicio = abrir(cliente, caso="paralela", variante="perdida_ventana")
    pre = avanzar(cliente, 1, 8, 59)
    assert "REC-A-01" not in pre["recepciones"]
    datos = avanzar(cliente, 1, 9)
    assert datos["recepciones"]["REC-A-01"]["fecha_efectiva"] == instante(1, 8).isoformat()
    assert avanzar(cliente, 1, 9) == datos
    retroceso = cliente.post(f"{BASE}/demo/avanzar", json={"hasta": instante(1, 8).isoformat()})
    assert retroceso.status_code == 409
    assert detalle(cliente, "paralela") == inicio
    assert cliente.post(f"{BASE}/demo/abrir", params={"variante": "perdida_ventana"}).status_code == 409
    assert abrir(cliente) == datos
