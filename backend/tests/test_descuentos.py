"""Control de descuentos: pasa o no pasa según COM-POL-002, alerta al gerente y beneficio solo como contexto."""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from agentes.acciones import filas, por_nombre
from agentes.descuentos import alternativas_descuentos
from agentes.investigacion import EvidenciaCliente
from agentes.orquestador import Orquestador
from contratos.alerta import EstadoAlerta
from contratos.paquete import DecisionHumana
from datos.clientes import Snapshot
from datos.descuentos import control_semanal, evidencia_vendedor, reglas, semana_cerrada
from plataforma.app import almacen
from tests.falsos import ClaudeFalso, decisor_ok
from vigia import descuentos as vigia

CORTE = date(2026, 9, 30)              # miércoles: la última semana cerrada es la del 21 al 27
SEMANA = date(2026, 9, 21)
GERENCIA = {"usuario": "gerencia.comercial", "rol": "gerencia"}
CIUDAD = {"V01": "Barranquilla", "V02": "Cartagena", "V03": "Barranquilla", "V04": "Cartagena",
          "V05": "Barranquilla", "V06": "Cali"}


class Datos:
    """Pedidos de una línea; cada vendedor tiene su cliente minorista (tope 10%, especial 13%)."""

    def __init__(self):
        self.pedidos, self.lineas, self.n = [], [], 0

    def linea(self, dia, vendedor, descuento=5.0, aprobacion="N", precio=100.0, costo=60.0, cantidad=10, sku="P1"):
        self.n += 1
        pedido = {"pedido_id": f"PED-{self.n}", "fecha": dia.isoformat(), "cliente_id": f"C-{vendedor}",
                  "vendedor_id": vendedor, "ciudad": CIUDAD[vendedor], "estado": "Facturado", "canal": "Televenta"}
        self.pedidos.append(pedido)
        self.lineas.append({**pedido, "sku": sku, "linea": "Hogar", "clase_abc": "A", "proveedor_id": "PR1",
                            "cantidad": cantidad, "precio_lista": 100.0, "precio_unitario": precio,
                            "descuento_pct": descuento, "aprobacion_especial": aprobacion,
                            "valor_neto": round(cantidad*precio*(1-descuento/100)), "costo_unitario": costo})

    def semanas(self, desde, hasta, vendedor, **kw):
        lunes = desde
        while lunes <= hasta:
            self.linea(lunes+timedelta(days=1), vendedor, **kw)
            lunes += timedelta(days=7)

    def snapshot(self, corte=CORTE):
        clientes = [{"cliente_id": f"C-{v}", "segmento": "Minoristas", "vendedor_id": v, "ciudad": c,
                     "fecha_alta": "2025-01-01", "plazo_dias": 30, "cupo_credito": 1000000} for v, c in CIUDAD.items()]
        precios = [{"sku": s, "fecha_vigencia": "2025-10-01", "precio_lista": 100.0} for s in ("P1", "P2")]
        return Snapshot(corte, self.pedidos, self.lineas, clientes, precios=precios)


@pytest.fixture
def datos():
    d = Datos()
    for v in CIUDAD:
        d.semanas(date(2026, 6, 1), SEMANA, v)        # historia en política para todos
    return d


def fila(control, vendedor):
    return next(v for v in control["vendedores"] if v["vendedor_id"] == vendedor)


def test_reglas_y_semanas_salen_de_la_politica():
    r = reglas(CORTE)
    assert r.topes["Minoristas"] == (10, 13) and r.marca == "S" and r.semanas_consecutivas == 2
    assert reglas(date(2025, 12, 31)) is None
    assert semana_cerrada(CORTE) == (SEMANA, date(2026, 9, 27))
    assert semana_cerrada(date(2026, 9, 27)) == (SEMANA, date(2026, 9, 27))
    assert semana_cerrada(date(2026, 9, 28)) == (SEMANA, date(2026, 9, 27))


def test_cada_regla_de_la_politica_decide_pasa_o_no_pasa(datos):
    dia = SEMANA+timedelta(days=2)
    datos.linea(dia, "V01", descuento=10)                      # en el tope
    datos.linea(dia, "V01", descuento=12, aprobacion="S")      # con aprobación, bajo el tope especial
    datos.linea(dia, "V02", descuento=12)                      # sobre el tope sin la marca
    datos.linea(dia, "V03", descuento=14, aprobacion="S")      # sobre el tope especial aun con la marca
    datos.linea(dia, "V04", descuento=0, precio=80)            # precio fuera de lista: 20% efectivo
    datos.linea(dia, "V05", descuento=5, costo=98)             # bajo costo con descuento permitido
    datos.linea(dia, "V06", descuento=12, costo=95)            # fuera de política y bajo costo
    c = control_semanal(datos.snapshot())
    assert fila(c, "V01")["resultado"] == "PASA"
    assert fila(c, "V02")["lineas_sobre_tope_sin_aprobacion"] == 1 and fila(c, "V02")["lineas_aprobables"] == 1
    assert fila(c, "V03")["lineas_sobre_tope_especial"] == 1 and fila(c, "V03")["lineas_aprobables"] == 0
    v4 = fila(c, "V04")
    assert v4["resultado"] == "NO PASA" and v4["lineas_precio_fuera_lista"] == 1 and v4["descuento_max_pct"] == 20
    assert v4["exceso_descuento_cop"] == 100       # 10 u x lista 100 x (20% - 10%)
    v5 = fila(c, "V05")
    assert v5["resultado"] == "PASA" and v5["lineas_bajo_costo_dentro_tope"] == 1
    v6 = fila(c, "V06")
    assert v6["resultado"] == "NO PASA" and v6["lineas_bajo_costo"] == 1 and v6["perdida_bajo_costo_cop"] == 70


def test_dos_semanas_seguidas_quitan_la_facultad_de_cotizar(datos):
    datos.linea(SEMANA-timedelta(days=13), "V02", descuento=12)   # semana del 7: falla
    datos.linea(SEMANA-timedelta(days=5), "V03", descuento=12)    # semana del 14: falla
    datos.linea(SEMANA+timedelta(days=1), "V02", descuento=12)    # semana del 21: falla tras una que pasa
    datos.linea(SEMANA+timedelta(days=1), "V03", descuento=12)    # semana del 21: segunda seguida
    c = control_semanal(datos.snapshot())
    assert fila(c, "V02")["semanas_consecutivas_no_pasa"] == 1 and not fila(c, "V02")["pierde_facultad_cotizar"]
    assert fila(c, "V03")["semanas_consecutivas_no_pasa"] == 2 and fila(c, "V03")["pierde_facultad_cotizar"]


def test_lo_posterior_al_corte_no_entra(datos):
    datos.linea(date(2026, 9, 29), "V02", descuento=25)
    assert fila(control_semanal(datos.snapshot(date(2026, 9, 28))), "V02")["resultado"] == "PASA"
    with pytest.raises(ValueError):
        control_semanal(datos.snapshot(date(2026, 9, 28)), date(2026, 10, 4))


def test_detector_una_alerta_por_vendedor_y_semana(datos):
    datos.linea(SEMANA-timedelta(days=5), "V02", descuento=12)
    datos.linea(SEMANA+timedelta(days=1), "V02", descuento=12, costo=95)
    s = datos.snapshot()
    nuevas = vigia.barrer(almacen, s)
    assert len(nuevas) == 1 and vigia.barrer(almacen, s) == []
    a = almacen.alertas[nuevas[0]]
    assert a.tipo == "descuento_fuera_politica" and a.entidad.entidad_id == "V02" and a.bandeja == "bandeja"
    assert a.severidad == "alta" and "2 semanas seguidas" in a.titulo
    assert all(q in almacen.consultas for q in a.evidence_refs)
    revision = [e for e in almacen.bitacora if e.tipo == "control_descuentos_semanal"][-1]
    assert revision.datos["no_pasan"] == ["V02"] and revision.datos["semana_fin"] == "2026-09-27"
    almacen.reiniciar(None)
    assert vigia.barrer(almacen, s) == nuevas                     # un reinicio vuelve a revisar


def test_medidas_obligatorias_estan_en_todas_las_alternativas(datos):
    datos.linea(SEMANA-timedelta(days=5), "V02", descuento=12)
    datos.linea(SEMANA+timedelta(days=1), "V02", descuento=12)
    datos.linea(SEMANA+timedelta(days=1), "V02", descuento=12, costo=95)
    consultas = {q.query_id: q for q in evidencia_vendedor(datos.snapshot(), "V02", date(2026, 9, 27))}
    alternativas = alternativas_descuentos(consultas)
    assert [a.accion_id for a in alternativas] == ["aplicar_politica_descuentos", "aplicar_politica_y_canalizar_aprobaciones"]
    for a in alternativas:
        textos = " ".join(p.descripcion for p in a.pasos)
        assert "facultad de cotizar sin revisión previa" in textos and "Gerencia General" in textos
        assert a.roles_permitidos == ["gerencia"] and a.parametros["vendedor_id"] == "V02"
        assert "Prohibic" in a.permitida_por or "bajo costo" in a.permitida_por


def test_mismo_precio_fuera_de_lista_en_varios_vendedores_se_marca_sin_eximir(datos):
    for v in ("V01", "V02"):
        datos.linea(SEMANA+timedelta(days=1), v, descuento=0, precio=62, sku="P2")
    consultas = {q.query_id: q for q in evidencia_vendedor(datos.snapshot(), "V01", date(2026, 9, 27))}
    patron = filas(por_nombre(consultas, "patron_comun_precio"))
    assert patron[0]["vendedores"] == "V01, V02" and patron[0]["descuento_efectivo_pct"] == 38
    assert filas(por_nombre(consultas, "control_descuentos_semana"))[0]["resultado"] == "NO PASA"
    pasos = " ".join(p.descripcion for p in alternativas_descuentos(consultas)[0].pasos)
    assert "mal cargado" in pasos and "Notificar a V01" in pasos


def test_beneficio_compara_con_pares_de_la_region(datos):
    for v in ("V01", "V02"):                                       # base: misma venta
        datos.semanas(date(2026, 7, 27), date(2026, 8, 17), v)
    datos.semanas(date(2026, 8, 31), SEMANA, "V02", descuento=20, cantidad=30)
    datos.semanas(date(2026, 8, 31), SEMANA, "V01", cantidad=10)
    consultas = {q.query_id: q for q in evidencia_vendedor(datos.snapshot(), "V02", date(2026, 9, 27))}
    b = filas(por_nombre(consultas, "beneficio_vendedor"))[0]
    assert b["semanas_comparadas"] == 4 and b["vendedores_pares_region"] == 4
    assert b["variacion_ventas_pct"] > b["variacion_ventas_pares_region_pct"]
    assert b["ventas_fuera_politica_cop"] == 4*2400 and b["margen_lineas_fuera_politica_pct"] == 25
    assert b["diferencia_ventas_vs_pares_pp"] == round(b["variacion_ventas_pct"]-b["variacion_ventas_pares_region_pct"], 1)


def _analisis(consultas, clasificacion="beneficio_aparente", cifra=None):
    control = por_nombre(consultas, "control_descuentos_semana"); c = filas(control)[0]
    beneficio = por_nombre(consultas, "beneficio_vendedor")
    n = c["lineas_fuera_politica"] if cifra is None else cifra
    return {"que_paso": f"{c['vendedor_id']} dio {n} descuentos sobre el tope sin aprobación.",
            "causa": {"texto": "Descuentos por encima del tope del segmento.", "confianza": "alta",
                      "query_ids": [control.query_id]},
            "afirmaciones": [{"texto": f"Tuvo {c['lineas_fuera_politica']} líneas fuera de política.",
                              "valores": [c["lineas_fuera_politica"]], "query_id": control.query_id,
                              "referencias": [{"columna": "lineas_fuera_politica", "fila": 0,
                                "valor": c["lineas_fuera_politica"], "unidad": "cantidad",
                                "entidad": c["vendedor_id"], "fecha_corte": str(control.fecha_corte)}]}],
            "riesgos_y_supuestos": ["La comparación con pares no prueba causalidad."],
            "evaluacion_beneficio": {"clasificacion": clasificacion, "query_ids": [beneficio.query_id],
                                     "justificacion": f"Sus ventas crecieron más que las de sus pares en {n} líneas."}}


def _modelo_descuentos(consultas, guion_analisis):
    return ClaudeFalso({"AnalisisDescuentoLLM": [f(consultas) for f in guion_analisis],
        "RedaccionEstratega": [{"accion_recomendada": "aplicar_politica_descuentos",
                                "resumen": "V02 no pasó el control; se aplican las medidas de la política.",
                                "riesgos": ["La relación con el vendedor puede resentirse."]}],
        "RespuestaDecisor": [decisor_ok("aplicar_politica_descuentos")]})


def _orquestar(datos, guion_analisis):
    datos.linea(SEMANA-timedelta(days=5), "V02", descuento=12)
    datos.linea(SEMANA+timedelta(days=1), "V02", descuento=12)
    s = datos.snapshot()
    [ident] = vigia.barrer(almacen, s)
    consultas = {q: almacen.consultas[q] for q in almacen.alertas[ident].evidence_refs}
    claude = _modelo_descuentos(consultas, guion_analisis)
    orquestador = Orquestador(claude, almacen, EvidenciaCliente(lambda corte: s))
    almacen.cambiar_estado(ident, EstadoAlerta.en_analisis, "prueba")
    orquestador.analizar(ident)
    return ident, orquestador, claude


def test_claude_evalua_el_beneficio_pero_no_cambia_las_medidas(datos):
    ident, orquestador, claude = _orquestar(datos, [_analisis])
    paquete = almacen.paquetes[ident]
    assert almacen.alertas[ident].estado == EstadoAlerta.propuesta
    assert paquete.evaluacion_beneficio.clasificacion == "beneficio_aparente"
    assert paquete.evaluacion_beneficio.modifica_resultado is False
    assert "COM-POL-002" in claude.llamadas[0]["mensajes"][0]["content"]
    for a in paquete.alternativas:
        assert any("facultad de cotizar sin revisión previa" in p.descripcion for p in a.pasos)
    decision = DecisionHumana(decision="aprobar", accion_id="aplicar_politica_descuentos", version_paquete=1, **GERENCIA)
    almacen.decidir(ident, decision)
    orquestador.reanudar(ident, decision)
    artefactos = almacen.sandbox[f"{ident}:aplicar_politica_descuentos:v1"]["artefactos"]
    assert "condicion_comercial" in {a["tipo"] for a in artefactos}
    assert almacen.alertas[ident].estado == EstadoAlerta.ejecutada


def test_cifra_inventada_en_la_justificacion_obliga_a_reintentar(datos):
    ident, _, claude = _orquestar(datos, [lambda q: _analisis(q, cifra=987), _analisis])
    assert [x["esquema"] for x in claude.llamadas].count("AnalisisDescuentoLLM") == 2
    assert almacen.paquetes[ident].evaluacion_beneficio is not None


def test_otro_rol_no_aprueba_ni_cambia_el_vendedor(datos):
    ident, orquestador, _ = _orquestar(datos, [_analisis])
    from agentes.ejecutor import AccionNoPermitida
    with pytest.raises(AccionNoPermitida):
        orquestador.validar_decision(ident, DecisionHumana(decision="aprobar", accion_id="aplicar_politica_descuentos",
                                                            usuario="ventas", rol="comercial"))
    with pytest.raises(AccionNoPermitida):
        orquestador.validar_decision(ident, DecisionHumana(decision="editar", accion_id="aplicar_politica_descuentos",
            parametros={"vendedor_id": "V01", "nota": "", "plazo_dias": 2}, **GERENCIA))


def test_api_control_semanal(monkeypatch, datos):
    from plataforma import app as api
    datos.linea(SEMANA+timedelta(days=1), "V02", descuento=12)
    s = datos.snapshot()
    monkeypatch.setattr(api, "fuente", lambda corte: s)
    almacen.fecha_simulada = CORTE
    cliente = TestClient(api.app)
    r = cliente.get("/descuentos/control")
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["semana_fin"] == "2026-09-27" and cuerpo["no_pasan"] == 1 and cuerpo["pasan"] == 5
    assert next(v for v in cuerpo["vendedores"] if v["vendedor_id"] == "V02")["alert_id"] is None
    assert cliente.post("/simulacion/evaluar").status_code == 200
    r = cliente.get("/descuentos/control")
    assert next(v for v in r.json()["vendedores"] if v["vendedor_id"] == "V02")["alert_id"] in almacen.alertas
    assert cliente.get("/descuentos/control", params={"semana_fin": "2026-10-04"}).status_code == 409
    assert cliente.get("/descuentos/control", params={"semana_fin": "2025-12-28"}).status_code == 422


def test_api_descuento_en_el_limite_y_medidas_por_reincidencia(monkeypatch, datos):
    from plataforma import app as api

    datos.linea(SEMANA-timedelta(days=5), "V02", descuento=12)
    dia = SEMANA + timedelta(days=1)
    for vendedor, precio, aprobacion in (
        ("V01", 89.95, "N"),  # 10,05% efectivo, en el límite de tolerancia.
        ("V02", 89.94, "N"),  # 10,06%, fuera de política por segundo cierre.
        ("V03", 89.96, "N"),  # 10,04%, dentro de la tolerancia.
        ("V04", 89.94, "S"),  # El mismo 10,06%, con aprobación especial.
        ("V05", 86.95, "S"),  # 13,05%, en el límite especial.
        ("V06", 86.94, "S"),  # 13,06%, por encima incluso con aprobación.
    ):
        datos.linea(dia, vendedor, descuento=0, precio=precio, cantidad=100, aprobacion=aprobacion)

    snapshot = datos.snapshot()
    monkeypatch.setattr(api, "fuente", lambda corte: snapshot)
    almacen.fecha_simulada = CORTE
    cliente = TestClient(api.app)

    evaluacion = cliente.post("/simulacion/evaluar")
    assert evaluacion.status_code == 200
    respuesta = cliente.get("/descuentos/control")
    assert respuesta.status_code == 200
    vendedores = {v["vendedor_id"]: v for v in respuesta.json()["vendedores"]}
    assert respuesta.json()["no_pasan"] == 2
    for vendedor in ("V01", "V03", "V04", "V05"):
        assert vendedores[vendedor]["resultado"] == "PASA"
        assert vendedores[vendedor]["alert_id"] is None
    assert vendedores["V06"]["resultado"] == "NO PASA"
    assert vendedores["V06"]["lineas_sobre_tope_especial"] == 1
    reincidente = vendedores["V02"]
    assert reincidente["resultado"] == "NO PASA"
    assert reincidente["lineas_precio_fuera_lista"] == 1
    assert reincidente["exceso_descuento_cop"] == 6
    assert reincidente["semanas_consecutivas_no_pasa"] == 2
    assert reincidente["pierde_facultad_cotizar"] is True

    ident = reincidente["alert_id"]
    assert ident in evaluacion.json()["alertas_creadas"]
    ruta = f"/alertas/{ident}"
    detalle = cliente.get(ruta).json()
    consultas = {q: almacen.consultas[q] for q in detalle["alerta"]["evidence_refs"]}
    orquestador = Orquestador(_modelo_descuentos(consultas, [_analisis]), almacen,
                             EvidenciaCliente(api.fuente))
    monkeypatch.setattr(api, "orquestador", orquestador)
    assert cliente.post(f"{ruta}/analizar").status_code == 202

    propuesta = cliente.get(ruta).json()
    assert propuesta["alerta"]["estado"] == "propuesta"
    assert propuesta["ejecuciones"] == []
    paquete = propuesta["paquete"]
    assert paquete["evaluacion_beneficio"]["clasificacion"] == "beneficio_aparente"
    assert paquete["evaluacion_beneficio"]["modifica_resultado"] is False
    assert cliente.post(f"{ruta}/decision", json={
        **GERENCIA, "decision": "aprobar", "accion_id": "aplicar_politica_descuentos",
        "version_paquete": paquete["version_paquete"],
    }).status_code == 200

    ejecutada = cliente.get(ruta).json()
    assert ejecutada["alerta"]["estado"] == "ejecutada"
    [ejecucion] = ejecutada["ejecuciones"]
    assert ejecucion["version_paquete"] == paquete["version_paquete"]
    [restriccion] = [a for a in ejecucion["artefactos"] if a["tipo"] == "condicion_comercial"]
    assert restriccion["estado"] == "borrador"
    assert "facultad de cotizar sin revisión previa" in restriccion["descripcion"]
