"""Quiebre de stock: cobertura y orden vencida por OPE-POL-007, proyección contra la próxima llegada,
opciones de proveedor con riesgo-beneficio y evaluación de JEV (o respaldo) por opción."""
from datetime import date, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from agentes.acciones import filas, por_nombre
from agentes.ejecutor import AccionNoPermitida, validar
from agentes.investigacion import EvidenciaCliente
from agentes.jev import ClienteJev
from agentes.orquestador import Orquestador
from agentes.quiebre import alternativas_quiebre
from contratos.alerta import EstadoAlerta
from contratos.paquete import DecisionHumana
from datos import quiebre as q
from datos.clientes import Snapshot
from inventario.datos import desde_tablas
from inventario.features import filas_origen
from plataforma.app import almacen
from tests.falsos import ClaudeFalso, decisor_ok
from vigia import quiebre as vigia

INICIO, FIN = date(2026, 5, 1), date(2026, 9, 30)
VENCE = date(2026, 8, 27)
LLEGA = date(2026, 9, 5)
GERENCIA = {"usuario": "gerencia.comercial", "rol": "gerencia"}
SKUS = {"B1": ("PRA", "A", 60.0), "B2": ("PRB", "A", 50.0), "B3": ("PRC", "B", 70.0), "B4": ("PRC", "C", 70.0)}
LEAD = {"PRA": 8, "PRB": 3, "PRC": 6}


class Kit:
    """Demanda de 10 unidades diarias por SKU en Medellín; B1 tiene una orden vencida el 27-ago."""

    def __init__(self, recibe_tarde=True):
        self.stock, self.pedidos, self.detalle, self.lineas = [], [], [], []
        self.ordenes = [
            *[{"oc_id": f"OC-H{i}{s}", "proveedor_id": SKUS[s][0], "sku": s, "bodega_id": "BOD-MDE",
               "fecha_oc": str(date(2026, 5, 1)+timedelta(days=20*i)), "fecha_esperada": str(date(2026, 5, 8)+timedelta(days=20*i)),
               "fecha_recibida": str(date(2026, 5, 8)+timedelta(days=20*i)), "cantidad": 200} for i in range(4) for s in SKUS],
            {"oc_id": "OC-VENCE", "proveedor_id": "PRA", "sku": "B1", "bodega_id": "BOD-MDE", "fecha_oc": "2026-08-19",
             "fecha_esperada": str(VENCE), "fecha_recibida": str(LLEGA) if recibe_tarde else "", "cantidad": 400}]
        n = 0
        dia = INICIO
        while dia <= FIN:
            for sku in SKUS:
                existencia = self.existencia(sku, dia)
                self.stock.append({"fecha": str(dia), "bodega_id": "BOD-MDE", "sku": sku, "existencia_inicial": existencia+10,
                                   "entradas": 0, "salidas": 10, "existencia_final": existencia})
                n += 1
                pedido = {"pedido_id": f"P{n}", "fecha": str(dia), "cliente_id": "C1", "vendedor_id": "V01",
                          "ciudad": "Medellín", "estado": "Facturado", "canal": "Televenta"}
                self.pedidos.append(pedido)
                self.detalle.append({"pedido_id": f"P{n}", "sku": sku, "cantidad": 10, "valor_neto": 950.0})
                self.lineas.append({**pedido, "sku": sku, "linea": "Bebidas", "clase_abc": SKUS[sku][1],
                                    "proveedor_id": SKUS[sku][0], "cantidad": 10, "precio_lista": 100.0,
                                    "precio_unitario": 100.0, "descuento_pct": 5.0, "aprobacion_especial": "N",
                                    "valor_neto": 950.0, "costo_unitario": SKUS[sku][2]})
            dia += timedelta(days=1)
        self.recibe_tarde = recibe_tarde

    @staticmethod
    def existencia(sku, dia):
        if sku == "B1":
            base = 160-10*(dia-date(2026, 8, 26)).days
            if dia < date(2026, 8, 1):
                return 400
            return max(0, base) + (400 if dia >= LLEGA else 0)
        if sku == "B3":
            return 50
        if sku == "B4":
            return 30
        return 1000

    def tablas(self, corte):
        productos = pd.DataFrame([{"sku": s, "linea": "Bebidas", "proveedor_id": p, "clase_abc": c, "unidad": "UND"}
                                  for s, (p, c, _) in SKUS.items()])
        proveedores = pd.DataFrame([{"proveedor_id": p, "nombre": p, "lead_time_dias": l, "pais": "Colombia"} for p, l in LEAD.items()])
        ordenes = pd.DataFrame(self.ordenes + [
            {"oc_id": "OC-B3", "proveedor_id": "PRC", "sku": "B3", "bodega_id": "BOD-MDE", "fecha_oc": str(corte-timedelta(days=3)),
             "fecha_esperada": str(corte+timedelta(days=2)), "fecha_recibida": "", "cantidad": 300}])
        return desde_tablas(pd.DataFrame(self.stock), pd.DataFrame(self.pedidos), pd.DataFrame(self.detalle), productos,
                            ordenes, proveedores, corte=corte, fecha_catalogo=FIN)

    def snapshot(self, corte):
        precios = [{"sku": s, "fecha_vigencia": "2025-10-01", "precio_lista": 100.0} for s in SKUS]
        costos = [{"sku": s, "proveedor_id": p, "fecha_vigencia": "2025-10-01", "costo_unitario": c} for s, (p, _, c) in SKUS.items()]
        clientes = [{"cliente_id": "C1", "segmento": "Minoristas", "vendedor_id": "V01", "ciudad": "Medellín",
                     "fecha_alta": "2025-01-01", "plazo_dias": 30, "cupo_credito": 1000000}]
        return Snapshot(corte, self.pedidos, self.lineas, clientes, precios=precios, costos=costos)


class ModeloFijo:
    """Doble del LightGBM: 12 unidades diarias para todo el periodo."""
    metadata = {"objetivo": "pedidos", "entrenado_hasta": "2026-07-31", "validacion": {}, "limitaciones": []}

    def pronosticar(self, datos, corte, meses):
        frame = filas_origen(datos.diario, corte, meses)
        frame["demanda_pronosticada"] = 12.0*frame.dias_periodo
        frame["metodo"] = "lightgbm"
        return frame


@pytest.fixture
def kit():
    return Kit()


def fila(control, sku):
    return next((f for f in control["filas"] if f["sku"] == sku), None)


def test_politica_y_formula_de_cobertura_salen_del_catalogo(kit):
    r = q.reglas(VENCE)
    assert r["cobertura"] == {"A": 10, "B": 7, "C": 5} and r["critico_dias"] == 5
    assert q.reglas(date(2025, 12, 31)) is None
    c = q.control_abastecimiento(kit.snapshot(VENCE), kit.tablas(VENCE))
    b3 = fila(c, "B3")
    assert b3["cobertura_dias"] == 5.0 and b3["estado"] == "bajo_minimo"


def test_orden_vencida_y_quiebre_antes_de_cualquier_llegada_es_peligro(kit):
    assert fila(q.control_abastecimiento(kit.snapshot(VENCE-timedelta(days=1)), kit.tablas(VENCE-timedelta(days=1))), "B1") is None
    f = fila(q.control_abastecimiento(kit.snapshot(VENCE), kit.tablas(VENCE)), "B1")
    assert f["estado"] == "en_peligro" and f["oc_vencida"] == "OC-VENCE" and f["oc_vencida_unidades"] == 400
    assert f["dias_hasta_quiebre"] == 15.0 and f["fecha_quiebre_estimada"] == date(2026, 9, 11)
    assert f["proxima_llegada"] is None and f["dias_sin_stock_sin_accion"] == 15
    assert f["ventas_en_riesgo_cop"] == 15*10*95 and f["metodo_demanda"] == "promedio_salidas_30d"


def test_la_orden_que_llega_tarde_no_es_futuro_visible(kit):
    f = fila(q.control_abastecimiento(kit.snapshot(VENCE), kit.tablas(VENCE)), "B1")
    assert f["proxima_llegada"] is None
    assert fila(q.control_abastecimiento(kit.snapshot(LLEGA+timedelta(days=1)), kit.tablas(LLEGA+timedelta(days=1))), "B1") is None


def test_demanda_del_modelo_ml_cambia_la_proyeccion(kit):
    f = fila(q.control_abastecimiento(kit.snapshot(VENCE), kit.tablas(VENCE), ModeloFijo()), "B1")
    assert f["metodo_demanda"] == "lightgbm" and f["demanda_diaria_proyectada"] == 12.0
    assert f["dias_hasta_quiebre"] == 12.5 and f["cantidad_recomendada_ml"] is not None


def test_proveedores_alternos_con_historial_y_costo_estimado(kit):
    s, datos = kit.snapshot(VENCE), kit.tablas(VENCE)
    f = fila(q.control_abastecimiento(s, datos), "B1")
    proveedores = {p["proveedor_id"]: p for p in q.proveedores_linea(s, datos, f)}
    assert proveedores["PRA"]["es_actual"] and proveedores["PRA"]["ordenes_retrasadas_abiertas"] == 1
    assert proveedores["PRA"]["cumplimiento_pct"] == 80.0
    assert proveedores["PRB"]["costo_unitario_cop"] == 50 and not proveedores["PRB"]["ha_suministrado_sku"]
    assert proveedores["PRC"]["costo_unitario_cop"] == 70 and proveedores["PRB"]["llegada_estimada"] == VENCE+timedelta(days=3)


def test_opciones_muestran_riesgo_beneficio_y_efecto_en_el_margen(kit):
    s, datos = kit.snapshot(VENCE), kit.tablas(VENCE)
    f = fila(q.control_abastecimiento(s, datos), "B1")
    opciones = {o["opcion"]: o for o in q.opciones(s, datos, f, q.proveedores_linea(s, datos, f))}
    assert set(opciones) == {"expeditar_proveedor_actual", "cambiar_proveedor", "puente_proveedor_alterno"}
    cambio, puente = opciones["cambiar_proveedor"], opciones["puente_proveedor_alterno"]
    assert cambio["proveedor_id"] == "PRB" and cambio["llega_antes_del_quiebre"] and cambio["dias_sin_stock_con_opcion"] == 0
    assert cambio["cantidad"] == 400 > puente["cantidad"] == 180
    assert cambio["diferencia_costo_total_cop"] == 400*(50-60) and cambio["margen_unitario_pct"] == 47.4
    assert cambio["beneficio_neto_cop"] == cambio["margen_protegido_cop"]-cambio["diferencia_costo_total_cop"]
    assert q.salvable(f, list(opciones.values())) == "salvable"


def test_vigia_una_alerta_por_sku_bodega_y_normaliza_al_recibir(kit):
    nuevas = vigia.barrer(almacen, kit.snapshot(VENCE), kit.tablas(VENCE))
    alertas = [almacen.alertas[i] for i in nuevas]
    bandeja = [a for a in alertas if a.bandeja == "bandeja"]
    assert [a.entidad.entidad_id for a in bandeja] == ["B1:BOD-MDE"]
    assert "OC-VENCE" in bandeja[0].titulo and bandeja[0].severidad == "alta"
    assert {a.entidad.entidad_id: a.bandeja for a in alertas}.get("B3:BOD-MDE") == "digest"
    assert "B4:BOD-MDE" not in {a.entidad.entidad_id for a in alertas}
    assert vigia.barrer(almacen, kit.snapshot(VENCE), kit.tablas(VENCE)) == []
    dia = LLEGA+timedelta(days=1)
    vigia.barrer(almacen, kit.snapshot(dia), kit.tablas(dia))
    assert bandeja[0].estado_episodio == "en_observacion"


def test_alternativas_incluyen_pasos_de_politica_y_son_inmutables(kit):
    vigia.barrer(almacen, kit.snapshot(VENCE), kit.tablas(VENCE))
    alerta = next(a for a in almacen.alertas.values() if a.entidad.entidad_id == "B1:BOD-MDE")
    consultas = {c: almacen.consultas[c] for c in alerta.evidence_refs}
    alternativas = alternativas_quiebre(consultas)
    assert [a.accion_id for a in alternativas] == ["expeditar_proveedor_actual", "cambiar_proveedor", "puente_proveedor_alterno"]
    for a in alternativas:
        assert "OC-VENCE" in a.pasos[0].descripcion and a.pasos[0].tipo == "borrador_contacto"
        assert "Margen unitario" in a.consecuencias and "Beneficio neto estimado" in a.consecuencias
    cambio = alternativas[1]
    assert "nunca ha suministrado" in cambio.consecuencias["Cumplimiento del proveedor"]
    assert any("cancelar la OC" in p.descripcion for p in cambio.pasos)
    with pytest.raises(AccionNoPermitida):
        validar(cambio, {**cambio.parametros, "proveedor_id": "PRC"})


def _respuesta_jev(payload):
    respuestas = {}
    for clave, pregunta in payload["questions"].items():
        if pregunta["type"] == "choice":
            opciones = list(pregunta["criteria"])
            probs = {o: (.6 if i == 1 else .4/(len(opciones)-1)) for i, o in enumerate(opciones)}
            respuestas[clave] = {"type": "choice", "choice": opciones[1], "probabilities": probs, "confidence": .7}
        else:
            valor = (.9 if clave == "peligro" else .8 if clave.startswith("exito:cambiar") else .55 if clave.startswith("exito:")
                     else .35 if clave.startswith("riesgo:cambiar") else .2 if clave.startswith("riesgo:") else
                     .05 if clave.startswith("inyeccion:") else .9)
            respuestas[clave] = {"type": "noul", "noul": valor}
    return {"model": "jev-1.13.0", "answers": respuestas, "usage": {"input_tokens": 900, "output_tokens": 20}}


def _analisis(consultas):
    r = por_nombre(consultas, "abastecimiento_sku")
    f = filas(r)[0]
    return {"que_paso": "La orden de PRA no llegó y no hay otra entrega programada.",
            "causa": {"texto": "Incumplimiento de entrega del proveedor.", "confianza": "alta", "estado": "hecho_observado",
                      "query_ids": [r.query_id]},
            "afirmaciones": [{"texto": f"Quedan {str(f['dias_hasta_quiebre']).replace('.', ',')} días de stock.",
                              "valores": [f["dias_hasta_quiebre"]], "query_id": r.query_id,
                              "referencias": [{"columna": "dias_hasta_quiebre", "fila": 0, "valor": f["dias_hasta_quiebre"],
                                               "unidad": "días", "entidad": "B1", "fecha_corte": str(r.fecha_corte)}]}],
            "riesgos_y_supuestos": ["El costo del proveedor alterno es una estimación."]}


def _orquestar(kit, monkeypatch, jev=None, decisor=None):
    monkeypatch.setattr(vigia, "cargar_inventario", lambda corte: (kit.tablas(corte), None))
    s = kit.snapshot(VENCE)
    almacen.fecha_simulada = VENCE
    [ident] = [i for i in vigia.barrer(almacen, s, kit.tablas(VENCE)) if almacen.alertas[i].bandeja == "bandeja"]
    consultas = {c: almacen.consultas[c] for c in almacen.alertas[ident].evidence_refs}
    guion = {"AnalisisLLM": [_analisis(consultas)],
             "RedaccionEstratega": [{"accion_recomendada": "cambiar_proveedor", "resumen": "Comprar al proveedor alterno.",
                                     "riesgos": ["El alterno no ha suministrado este SKU."]}]}
    if decisor:
        guion["RespuestaDecisor"] = [decisor]
    claude = ClaudeFalso(guion)
    orquestador = Orquestador(claude, almacen, EvidenciaCliente(lambda corte: s), jev=jev)
    almacen.cambiar_estado(ident, EstadoAlerta.en_analisis, "prueba")
    orquestador.analizar(ident)
    return ident, orquestador, claude


def test_jev_valida_el_peligro_y_evalua_cada_opcion(kit, monkeypatch):
    enviados = []
    jev = ClienteJev("prueba", transporte=lambda p: enviados.append(p) or _respuesta_jev(p))
    ident, orquestador, _ = _orquestar(kit, monkeypatch, jev=jev)
    paquete = almacen.paquetes[ident]
    ev = paquete.evaluacion_opciones
    assert ev.proveedor == "jev" and ev.probabilidad_peligro == .9 and not ev.calibrado_en_dominio
    por_opcion = {o.accion_id: o for o in ev.opciones}
    assert por_opcion["cambiar_proveedor"].probabilidad_exito == .8 and por_opcion["cambiar_proveedor"].probabilidad_riesgo == .35
    assert {"peligro", "exito:cambiar_proveedor", "riesgo:puente_proveedor_alterno"} <= set(enviados[0]["questions"])
    assert "abastecimiento" in enviados[0]["state"]["evidencia_calculada"]
    decision = DecisionHumana(decision="aprobar", accion_id="cambiar_proveedor", version_paquete=1, **GERENCIA)
    almacen.decidir(ident, decision)
    orquestador.reanudar(ident, decision)
    artefactos = almacen.sandbox[f"{ident}:cambiar_proveedor:v1"]["artefactos"]
    assert {"borrador_contacto", "condicion_comercial", "tarea"} <= {a["tipo"] for a in artefactos}
    assert almacen.alertas[ident].estado == EstadoAlerta.ejecutada


def test_sin_jev_el_respaldo_evalua_las_opciones(kit, monkeypatch):
    decisor = {**decisor_ok("cambiar_proveedor"), "probabilidad_peligro": .4,
               "opciones": [{"accion_id": a, "probabilidad_exito": .5, "probabilidad_riesgo": .3}
                            for a in ("expeditar_proveedor_actual", "cambiar_proveedor", "puente_proveedor_alterno")]}
    ident, _, claude = _orquestar(kit, monkeypatch, decisor=decisor)
    paquete = almacen.paquetes[ident]
    assert paquete.evaluacion_opciones.proveedor == "alternativa" and len(paquete.evaluacion_opciones.opciones) == 3
    assert paquete.recomendacion.discrepancia
    assert "probabilidad_peligro" in claude.llamadas[-1]["mensajes"][0]["content"]


def test_api_riesgo_de_abastecimiento(kit, monkeypatch):
    from plataforma import app as api
    monkeypatch.setattr(api, "fuente", lambda c: kit.snapshot(c))
    monkeypatch.setattr(vigia, "cargar_inventario", lambda corte: (kit.tablas(corte), None))
    almacen.fecha_simulada = VENCE
    cliente = TestClient(api.app)
    r = cliente.get("/inventario/riesgo")
    assert r.status_code == 200
    b1 = next(f for f in r.json()["filas"] if f["sku"] == "B1")
    assert b1["estado"] == "en_peligro" and b1["alert_id"] is None
    assert cliente.post("/simulacion/evaluar").status_code == 200
    b1 = next(f for f in cliente.get("/inventario/riesgo").json()["filas"] if f["sku"] == "B1")
    assert b1["alert_id"] in almacen.alertas and b1["bandeja"] == "bandeja"
