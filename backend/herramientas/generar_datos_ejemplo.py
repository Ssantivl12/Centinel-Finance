"""Regenera plataforma/datos_ejemplo.json con consultas reales sobre los CSV del kit (DuckDB).

Uso desde backend/:  KIT_DIR=../data/Kit_Equipos uv run --with duckdb python herramientas/generar_datos_ejemplo.py
Los detectores reales reemplazan estos datos; el script existe para que cada cifra de ejemplo sea reproducible.
"""
import glob
import hashlib
import itertools
import json
import os
from datetime import date, datetime, timezone
from pathlib import Path

import duckdb

KIT = Path(os.environ.get("KIT_DIR", "../data/Kit_Equipos")) / "datos" / "csv"
OUT = Path(__file__).resolve().parents[1] / "plataforma" / "datos_ejemplo.json"
PAQUETE_PRUEBA = Path(__file__).resolve().parents[1] / "tests" / "datos" / "paquete_a0001.json"
CORTE = "2026-09-30"
C = f"DATE '{CORTE}'"
NOW = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc).isoformat()

con = duckdb.connect()
for f in glob.glob(f"{KIT}/*.csv"):
    con.execute(f"CREATE TABLE {os.path.basename(f)[:-4]} AS SELECT * FROM read_csv_auto('{f}')")
con.execute("""CREATE VIEW v_ventas AS SELECT p.pedido_id, p.fecha, p.cliente_id, c.segmento, p.vendedor_id, p.ciudad, d.sku,
 pr.linea, pr.proveedor_id, d.cantidad, d.precio_lista, d.precio_unitario, d.descuento_pct, d.aprobacion_especial, d.valor_neto,
 d.cantidad*d.costo_unitario costo_total, d.costo_unitario, p.estado FROM pedidos p JOIN pedidos_detalle d USING(pedido_id)
 JOIN clientes c USING(cliente_id) JOIN productos pr USING(sku) WHERE p.estado <> 'Cancelado'""")

consultas = {}

def f(x):
    return f"{round(x, 1):g}".replace(".", ",")
seq = itertools.count(1)

def jsonable(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if hasattr(v, "__float__") and not isinstance(v, (int, float)):
        return float(v)
    return v

def run(nombre, parametros, sql):
    r = con.execute(sql)
    cols = [d[0] for d in r.description]
    filas = [[jsonable(x) for x in row] for row in r.fetchall()]
    qid = f"Q-{next(seq):04d}"
    consultas[qid] = {
        "query_id": qid, "nombre": nombre, "parametros": parametros, "fecha_corte": CORTE,
        "columnas": cols, "filas": filas, "recortado": False,
        "sql_hash": hashlib.sha256(" ".join(sql.split()).encode()).hexdigest()[:16],
        "ejecutada_en": NOW,
    }
    return qid, [dict(zip(cols, f)) for f in filas]

def alerta(**kw):
    base = {"version_schema": "1.0", "alertas_agrupadas": 1, "politica_refs": [], "fecha_simulada": CORTE,
            "creada_en": NOW}
    base.update(kw)
    base["historial_estados"] = [{"estado": "nueva", "actor": "vigia", "en": NOW}]
    if kw["estado"] != "nueva":
        if kw["estado"] in ("en_analisis", "propuesta"):
            base["historial_estados"].append({"estado": "en_analisis", "actor": "orquestador", "en": NOW})
        if kw["estado"] == "propuesta":
            base["historial_estados"].append({"estado": "propuesta", "actor": "orquestador", "en": NOW})
    return base

alertas, paquetes = [], []

q_tend, tend = run("tendencia_dias_pago", {"cliente_id": "C0496"}, f"""
SELECT strftime(date_trunc('month', f.fecha_factura), '%Y-%m') AS mes, round(avg(p.fecha_pago - f.fecha_factura), 1) AS dias_pago_prom,
 count(*) AS facturas_pagadas FROM facturas f JOIN pagos p USING (factura_id)
WHERE f.cliente_id = 'C0496' AND p.fecha_pago <= {C} GROUP BY 1 ORDER BY 1""")
q_age, age = run("antiguedad_cartera", {"cliente_id": "C0496"}, f"""
WITH pag AS (SELECT factura_id, sum(valor) pagado FROM pagos WHERE fecha_pago <= {C} GROUP BY 1)
SELECT CASE WHEN {C} - fecha_vencimiento <= 0 THEN 'al_dia' WHEN {C} - fecha_vencimiento <= 15 THEN '1_15'
 WHEN {C} - fecha_vencimiento <= 30 THEN '16_30' WHEN {C} - fecha_vencimiento <= 60 THEN '31_60' ELSE 'mas_60' END AS tramo,
 count(*) AS facturas, CAST(round(sum(valor_total - coalesce(pagado, 0))) AS BIGINT) AS saldo_cop
FROM facturas LEFT JOIN pag USING (factura_id)
WHERE cliente_id = 'C0496' AND fecha_factura <= {C} AND valor_total > coalesce(pagado, 0) GROUP BY 1 ORDER BY 1""")
q_exp, exp = run("exposicion_cliente", {"cliente_id": "C0496"}, f"""
WITH pag AS (SELECT factura_id, sum(valor) pagado FROM pagos WHERE fecha_pago <= {C} GROUP BY 1),
f AS (SELECT f.*, coalesce(pagado, 0) pagado FROM facturas f LEFT JOIN pag USING (factura_id) WHERE fecha_factura <= {C}),
k AS (SELECT cliente_id, sum(valor_total - pagado) abierto, sum(CASE WHEN fecha_vencimiento < {C} THEN valor_total - pagado ELSE 0 END) vencido,
 max(CASE WHEN valor_total > pagado THEN {C} - fecha_vencimiento END) max_dias_vencido FROM f GROUP BY 1)
SELECT k.cliente_id, c.segmento, c.plazo_dias, c.cupo_credito AS cupo_cop, CAST(round(k.abierto) AS BIGINT) AS saldo_abierto_cop,
 CAST(round(k.vencido) AS BIGINT) AS saldo_vencido_cop, k.max_dias_vencido,
 round(100 * k.vencido / (SELECT sum(vencido) FROM k), 1) AS pct_vencido_total,
 (SELECT max(fecha_factura) FROM facturas WHERE cliente_id = 'C0496' AND fecha_factura <= {C}) AS ultima_factura
FROM k JOIN clientes c USING (cliente_id) WHERE k.cliente_id = 'C0496'""")
e = exp[0]
hist = [r["dias_pago_prom"] for r in tend if r["mes"] < "2026-04"]
base_dp = round(sum(hist) / len(hist), 1)
ult = [r for r in tend if r["mes"] <= "2026-07"][-1]
tr = {r["tramo"]: r for r in age}
alertas.append(alerta(
    alert_id="A-0001", tipo="mora_creciente",
    entidad={"tipo_entidad": "cliente", "entidad_id": "C0496", "etiqueta": "Cliente C0496 · Mayoristas"},
    clave_causa="cliente:C0496",
    titulo=f"C0496 pasó de pagar en {f(base_dp)} a {f(ult['dias_pago_prom'])} días y concentra el {f(e['pct_vencido_total'])}% del vencido",
    severidad="alta", bandeja="bandeja",
    impacto={"monto_cop": e["saldo_vencido_cop"], "tipo_impacto": "en_riesgo", "formula_id": "saldo_vencido", "query_ids": [q_exp]},
    confianza={"valor": 0.9, "nivel": "alta", "motivo": "Tendencia sostenida de cuatro meses y saldo vencido verificable"},
    metricas=[
        {"nombre": "dias_pago_prom", "valor": ult["dias_pago_prom"], "linea_base": base_dp, "unidad": "días",
         "umbral": "aumento > 50% vs histórico", "query_id": q_tend},
        {"nombre": "pct_vencido_total", "valor": e["pct_vencido_total"], "unidad": "%", "umbral": "> 10% del vencido total", "query_id": q_exp},
        {"nombre": "saldo_abierto", "valor": e["saldo_abierto_cop"], "linea_base": e["cupo_cop"], "unidad": "COP",
         "umbral": "saldo > cupo", "query_id": q_exp},
    ],
    evidence_refs=[q_tend, q_age, q_exp],
    politica_refs=[{"codigo": "FIN-POL-004", "seccion": "4"}, {"codigo": "FIN-POL-004", "seccion": "5"}],
    detector={"detector_id": "mora_tendencia", "detector_version": "ejemplo-0"}, estado="nueva"))

alt = lambda aid, desc, tramo, regla, resp: {
    "accion_id": aid, "descripcion": desc, "parametros": {"cliente_id": "C0496"},
    "impacto_esperado": {"monto_cop": tr[tramo]["saldo_cop"], "formula_id": f"saldo_tramo_{tramo}",
                         "supuestos": ["Monto del tramo según la antigüedad de facturas abiertas al día simulado"], "query_ids": [q_age]},
    "permitida_por": regla, "responsable": resp, "riesgos": []}
paquetes.append({
    "version_schema": "1.0", "alert_id": "A-0001", "version_paquete": 1,
    "resumen": f"C0496 paga cada vez más tarde: de {f(base_dp)} a {f(ult['dias_pago_prom'])} días, y sigue comprando con el saldo sobre su cupo.",
    "que_paso": f"Desde abril de 2026 los días de pago del cliente subieron mes a mes. Hoy tiene un saldo vencido que es el {f(e['pct_vencido_total'])}% de toda la cartera vencida y su factura más atrasada lleva {e['max_dias_vencido']} días vencida.",
    "causa": {"texto": "Deterioro progresivo del comportamiento de pago, no un atraso puntual: el aumento es sostenido mes a mes y el cliente mantiene compras.",
              "confianza": {"valor": 0.85, "nivel": "alta", "motivo": "Cuatro meses consecutivos de aumento"}, "query_ids": [q_tend, q_exp]},
    "afirmaciones": [
        {"texto": f"Entre octubre y marzo pagaba en promedio a {f(base_dp)} días; en julio, a {f(ult['dias_pago_prom'])} días.",
         "valores": [base_dp, ult["dias_pago_prom"]], "query_id": q_tend},
        {"texto": f"Su saldo vencido es el {f(e['pct_vencido_total'])}% del vencido total de la empresa.",
         "valores": [e["pct_vencido_total"]], "query_id": q_exp},
        {"texto": f"El saldo abierto de {e['saldo_abierto_cop']:,} supera el cupo de {e['cupo_cop']:,}.".replace(",", "."),
         "valores": [e["saldo_abierto_cop"], e["cupo_cop"]], "query_id": q_exp},
    ],
    "politica_aplicable": [
        {"codigo": "FIN-POL-004", "seccion": "4", "chunk_id": "FIN-POL-004#4",
         "extracto": "31 a 60 días vencido: Pedidos nuevos solo de contado. Responsable: Jefe de cartera.", "marcado_sospechoso": False},
        {"codigo": "FIN-POL-004", "seccion": "5", "chunk_id": "FIN-POL-004#5",
         "extracto": "Se considera señal de alerta que un cliente aumente su tiempo promedio de pago en más de 50% frente a su histórico, aunque aún no supere el plazo, o que concentre más del 10% de la cartera vencida total.",
         "marcado_sospechoso": False},
    ],
    "alternativas": [
        alt("pedidos_solo_contado", "Pasar los pedidos nuevos de C0496 a contado hasta normalizar la cartera.", "31_60",
            "FIN-POL-004 sección 4, tramo 31 a 60 días", "Jefe de cartera"),
        alt("llamada_acuerdo_pago", "Llamar al cliente, acordar un plan de pago y alertar al vendedor.", "16_30",
            "FIN-POL-004 sección 4, tramo 16 a 30 días", "Analista de cartera y vendedor"),
        alt("recordatorio_pago", "Enviar recordatorio de pago por escrito con copia al vendedor.", "1_15",
            "FIN-POL-004 secciones 4 y 6", "Analista de cartera"),
    ],
    "recomendacion": {"estratega_accion_id": "pedidos_solo_contado", "decisor": None, "discrepancia": False,
                      "confianza_global": {"valor": 0.85, "nivel": "alta"}},
    "riesgos_y_supuestos": ["Los meses de agosto y septiembre aún tienen facturas sin pagar, por eso no entran en la tendencia",
                            "Pasar a contado puede reducir las compras del cliente"],
    "memoria_aplicada": [],
    "verificacion": {"cifras_verificadas": 6, "cifras_no_verificadas": [], "resultado": "ok"},
    "trazas": None, "creado_en": NOW})

q_marg, marg = run("historial_margen_linea", {"linea": "Hogar", "semanas": 12}, f"""
SELECT strftime(date_trunc('week', fecha), '%Y-%m-%d') AS semana, round(100 * (1 - sum(costo_total) / sum(valor_neto)), 2) AS margen_pct
FROM v_ventas WHERE linea = 'Hogar' AND fecha <= {C} GROUP BY 1 ORDER BY 1 DESC LIMIT 12""")
q_alza, alza = run("alza_costo_sin_ajuste", {"proveedor_id": "PR08"}, f"""
WITH c AS (SELECT sku, fecha_vigencia, costo_unitario, lag(costo_unitario) OVER (PARTITION BY sku ORDER BY fecha_vigencia) costo_previo FROM costos_proveedor)
SELECT c.sku, strftime(c.fecha_vigencia, '%Y-%m-%d') AS fecha_alza, c.costo_previo, c.costo_unitario,
 round(100 * (c.costo_unitario / c.costo_previo - 1), 1) AS alza_pct
FROM c JOIN productos p USING (sku) WHERE p.proveedor_id = 'PR08' AND c.costo_unitario / c.costo_previo - 1 > 0.05 AND c.fecha_vigencia <= {C}
AND NOT EXISTS (SELECT 1 FROM lista_precios l WHERE l.sku = c.sku AND l.fecha_vigencia BETWEEN c.fecha_vigencia AND c.fecha_vigencia + 14) ORDER BY 1""")
skus = [r["sku"] for r in alza]
fecha_alza = alza[0]["fecha_alza"]
sk = ",".join(f"'{s}'" for s in skus)
q_perd, perd = run("margen_perdido_por_alza", {"skus": skus, "desde": fecha_alza}, f"""
WITH prev AS (SELECT sku, costo_unitario AS costo_previo FROM (SELECT sku, costo_unitario, row_number() OVER (PARTITION BY sku ORDER BY fecha_vigencia DESC) rn
 FROM costos_proveedor WHERE fecha_vigencia < DATE '{fecha_alza}') WHERE rn = 1)
SELECT CAST(round(sum(v.cantidad * (v.costo_unitario - prev.costo_previo))) AS BIGINT) AS margen_perdido_cop
FROM v_ventas v JOIN prev USING (sku) WHERE v.sku IN ({sk}) AND v.fecha >= DATE '{fecha_alza}' AND v.fecha <= {C}""")
ultimas = marg[:3]
base_rows = marg[3:11]
base_m = round(sum(r["margen_pct"] for r in base_rows) / len(base_rows), 1)
act_m = ultimas[0]["margen_pct"]
alertas.append(alerta(
    alert_id="A-0002", tipo="margen_erosion",
    entidad={"tipo_entidad": "linea", "entidad_id": "Hogar", "etiqueta": "Línea Hogar"},
    clave_causa="proveedor:PR08",
    titulo=f"El margen de Hogar bajó a {f(act_m)}% frente a {f(base_m)}% de base; el proveedor PR08 subió costos en {len(skus)} SKU",
    severidad="alta", bandeja="bandeja",
    impacto={"monto_cop": perd[0]["margen_perdido_cop"], "tipo_impacto": "recuperable", "formula_id": "margen_perdido_por_alza", "query_ids": [q_perd]},
    confianza={"valor": 0.9, "nivel": "alta", "motivo": "Alza de costo registrada y precio de lista sin cambio"},
    metricas=[{"nombre": "margen_pct", "valor": act_m, "linea_base": base_m, "unidad": "%",
               "umbral": "caída > 3 puntos vs. 8 semanas previas o bajo 25%", "query_id": q_marg}],
    evidence_refs=[q_marg, q_alza, q_perd],
    politica_refs=[{"codigo": "OPE-POL-007", "seccion": "4"}],
    alertas_agrupadas=len(skus),
    detector={"detector_id": "margen_linea", "detector_version": "ejemplo-0"}, estado="en_analisis"))

q_cob, cob = run("estado_inventario", {"sku": "P0119", "bodega_id": "BOD-MDE"}, f"""
WITH dem AS (SELECT avg(salidas) d FROM inventario_diario WHERE sku = 'P0119' AND bodega_id = 'BOD-MDE' AND fecha > {C} - 30 AND fecha <= {C})
SELECT i.sku, p.nombre, p.clase_abc, i.existencia_final AS existencia, round(dem.d, 1) AS demanda_prom_30d,
 round(i.existencia_final / dem.d, 1) AS cobertura_dias
FROM inventario_diario i JOIN productos p USING (sku), dem WHERE i.sku = 'P0119' AND i.bodega_id = 'BOD-MDE' AND i.fecha = {C}""")
q_oc, oc = run("oc_retrasadas", {"sku": "P0119", "bodega_id": "BOD-MDE"}, f"""
SELECT oc_id, proveedor_id, strftime(fecha_oc, '%Y-%m-%d') fecha_oc, strftime(fecha_esperada, '%Y-%m-%d') fecha_esperada, cantidad,
 {C} - fecha_esperada AS dias_retraso
FROM ordenes_compra WHERE sku = 'P0119' AND bodega_id = 'BOD-MDE' AND fecha_esperada < {C} AND (fecha_recibida IS NULL OR fecha_recibida > {C})""")
q_pend, pend = run("pedidos_pendientes", {"sku": "P0119", "bodega_id": "BOD-MDE"}, f"""
SELECT count(*) AS lineas, sum(d.cantidad) AS unidades, CAST(round(sum(d.valor_neto)) AS BIGINT) AS valor_cop
FROM pedidos p JOIN pedidos_detalle d USING (pedido_id)
WHERE d.sku = 'P0119' AND p.estado = 'Pendiente de despacho' AND p.ciudad IN ('Medellín','Pereira','Barranquilla','Cartagena')""")
cb = cob[0]
alertas.append(alerta(
    alert_id="A-0003", tipo="quiebre_stock",
    entidad={"tipo_entidad": "sku_bodega", "entidad_id": "P0119@BOD-MDE", "etiqueta": f"{cb['nombre']} · Bodega Medellín"},
    clave_causa="oc:" + oc[0]["oc_id"],
    titulo=f"{cb['nombre']} tiene {f(cb['cobertura_dias'])} días de cobertura en Medellín y la orden {oc[0]['oc_id']} lleva {oc[0]['dias_retraso']} días de retraso",
    severidad="critica", bandeja="bandeja",
    impacto={"monto_cop": pend[0]["valor_cop"], "tipo_impacto": "en_riesgo", "formula_id": "valor_pedidos_pendientes", "query_ids": [q_pend]},
    confianza={"valor": 0.95, "nivel": "alta", "motivo": "Existencia y orden retrasada registradas"},
    metricas=[{"nombre": "cobertura_dias", "valor": cb["cobertura_dias"], "linea_base": 10, "unidad": "días",
               "umbral": "< 5 días con pedidos pendientes (crítico)", "query_id": q_cob}],
    evidence_refs=[q_cob, q_oc, q_pend],
    politica_refs=[{"codigo": "OPE-POL-007", "seccion": "2"}, {"codigo": "OPE-POL-007", "seccion": "3"}],
    detector={"detector_id": "cobertura_inventario", "detector_version": "ejemplo-0"}, estado="nueva"))

q_desc, desc = run("descuentos_por_vendedor", {"vendedor_id": "V03"}, f"""
SELECT v.vendedor_id, count(*) AS lineas, count(DISTINCT date_trunc('week', v.fecha)) AS semanas, strftime(min(v.fecha), '%Y-%m-%d') AS desde,
 CAST(round(sum(v.cantidad * v.precio_unitario * (v.descuento_pct - t.tope_descuento_pct) / 100)) AS BIGINT) AS descuento_en_exceso_cop
FROM v_ventas v JOIN ref_topes_descuento t USING (segmento)
WHERE v.descuento_pct > t.tope_descuento_pct AND v.aprobacion_especial = 'N' AND v.vendedor_id = 'V03' AND v.fecha <= {C} GROUP BY 1""")
d4 = desc[0]
alertas.append(alerta(
    alert_id="A-0004", tipo="descuento_fuera_politica",
    entidad={"tipo_entidad": "vendedor", "entidad_id": "V03", "etiqueta": "Vendedor V03 · Caribe"},
    clave_causa="vendedor:V03",
    titulo=f"El vendedor V03 dio {d4['lineas']} descuentos sobre el tope sin aprobación en {d4['semanas']} semanas",
    severidad="media", bandeja="bandeja",
    impacto={"monto_cop": d4["descuento_en_exceso_cop"], "tipo_impacto": "recuperable", "formula_id": "descuento_en_exceso", "query_ids": [q_desc]},
    confianza={"valor": 0.95, "nivel": "alta", "motivo": "Incumplimiento directo de la política"},
    metricas=[{"nombre": "lineas_fuera_politica", "valor": d4["lineas"], "unidad": "líneas", "umbral": "cualquier línea", "query_id": q_desc}],
    evidence_refs=[q_desc], politica_refs=[{"codigo": "COM-POL-002", "seccion": "2"}, {"codigo": "COM-POL-002", "seccion": "5"}],
    alertas_agrupadas=d4["semanas"],
    detector={"detector_id": "descuentos_vendedor", "detector_version": "ejemplo-0"}, estado="nueva"))

q_act, act = run("actividad_cliente", {"cliente_id": "C0061"}, f"""
WITH p AS (SELECT fecha, fecha - lag(fecha) OVER (ORDER BY fecha) g FROM pedidos WHERE cliente_id = 'C0061' AND estado <> 'Cancelado' AND fecha <= {C})
SELECT count(*) AS pedidos, round(avg(g), 1) AS intervalo_prom_dias, round(stddev(g) / avg(g), 2) AS coef_variacion,
 strftime(max(fecha), '%Y-%m-%d') AS ultima_compra, {C} - max(fecha) AS dias_sin_comprar,
 round(({C} - max(fecha)) / avg(g), 1) AS veces_intervalo_habitual FROM p""")
q_v5, v5 = run("ventas_cliente_12m", {"cliente_id": "C0061"}, f"""
SELECT CAST(round(sum(valor_neto)) AS BIGINT) AS ventas_12m_cop, CAST(round(sum(valor_neto) / 12) AS BIGINT) AS ventas_mes_prom_cop
FROM v_ventas WHERE cliente_id = 'C0061' AND fecha <= {C}""")
a5 = act[0]
alertas.append(alerta(
    alert_id="A-0005", tipo="cliente_en_fuga",
    entidad={"tipo_entidad": "cliente", "entidad_id": "C0061", "etiqueta": "Cliente C0061 · Mayoristas"},
    clave_causa="cliente:C0061",
    titulo=f"C0061 compraba cada {f(a5['intervalo_prom_dias'])} días y lleva {a5['dias_sin_comprar']} sin comprar",
    severidad="alta", bandeja="bandeja",
    impacto={"monto_cop": v5[0]["ventas_mes_prom_cop"], "tipo_impacto": "en_riesgo", "formula_id": "ventas_mes_promedio", "query_ids": [q_v5]},
    confianza={"valor": 0.85, "nivel": "alta", "motivo": "Comprador muy regular, silencio de más de diez intervalos"},
    metricas=[{"nombre": "veces_intervalo_habitual", "valor": a5["veces_intervalo_habitual"], "linea_base": 3, "unidad": "veces",
               "umbral": "> 3 veces en compradores regulares", "query_id": q_act}],
    evidence_refs=[q_act, q_v5],
    detector={"detector_id": "actividad_cliente", "detector_version": "ejemplo-0"}, estado="nueva"))

q_pfl, pfl = run("precio_vs_lista", {"sku": "P0097"}, f"""
SELECT d.sku, pr.nombre, count(*) AS lineas, strftime(min(p.fecha), '%Y-%m-%d') AS desde, strftime(max(p.fecha), '%Y-%m-%d') AS hasta,
 round(avg(d.precio_unitario / d.precio_lista - 1) * 100, 1) AS pct_vs_lista, count(DISTINCT p.vendedor_id) AS vendedores,
 count(DISTINCT p.cliente_id) AS clientes, CAST(round(sum(d.cantidad * (d.precio_lista - d.precio_unitario))) AS BIGINT) AS diferencia_cop
FROM pedidos_detalle d JOIN pedidos p USING (pedido_id) JOIN productos pr USING (sku)
WHERE d.precio_unitario <> d.precio_lista AND d.sku = 'P0097' AND p.fecha <= {C} GROUP BY 1, 2""")
h = pfl[0]
alertas.append(alerta(
    alert_id="A-0006", tipo="precio_fuera_lista",
    entidad={"tipo_entidad": "sku", "entidad_id": "P0097", "etiqueta": h["nombre"]},
    clave_causa="sku:P0097:precio",
    titulo=f"{h['nombre']} se vendió {f(abs(h['pct_vs_lista']))}% bajo el precio de lista en {h['lineas']} líneas",
    severidad="alta", bandeja="bandeja",
    impacto={"monto_cop": h["diferencia_cop"], "tipo_impacto": "recuperable", "formula_id": "diferencia_vs_lista", "query_ids": [q_pfl]},
    confianza={"valor": 0.8, "nivel": "media", "motivo": "La lista de precios no cambió; falta confirmar si hubo una promoción"},
    metricas=[{"nombre": "pct_vs_lista", "valor": h["pct_vs_lista"], "linea_base": 0, "unidad": "%", "umbral": "precio distinto a lista", "query_id": q_pfl}],
    evidence_refs=[q_pfl], politica_refs=[{"codigo": "COM-POL-002", "seccion": "4"}],
    detector={"detector_id": "precio_vs_lista", "detector_version": "ejemplo-0"}, estado="nueva"))

q_dg, dg = run("exposicion_cliente", {"cliente_id": "C0063"}, f"""
WITH pag AS (SELECT factura_id, sum(valor) pagado FROM pagos WHERE fecha_pago <= {C} GROUP BY 1)
SELECT f.cliente_id, CAST(round(sum(CASE WHEN fecha_vencimiento < {C} THEN valor_total - coalesce(pagado, 0) ELSE 0 END)) AS BIGINT) AS saldo_vencido_cop,
 max(CASE WHEN valor_total > coalesce(pagado, 0) THEN {C} - fecha_vencimiento END) AS max_dias_vencido
FROM facturas f LEFT JOIN pag USING (factura_id) WHERE f.cliente_id = 'C0063' AND fecha_factura <= {C} GROUP BY 1""")
g = dg[0]
alertas.append(alerta(
    alert_id="A-0007", tipo="cartera_vencida",
    entidad={"tipo_entidad": "cliente", "entidad_id": "C0063", "etiqueta": "Cliente C0063 · Grandes superficies"},
    clave_causa="cliente:C0063",
    titulo=f"C0063 tiene facturas con {g['max_dias_vencido']} días de vencidas",
    severidad="media", bandeja="digest",
    impacto={"monto_cop": g["saldo_vencido_cop"], "tipo_impacto": "en_riesgo", "formula_id": "saldo_vencido", "query_ids": [q_dg]},
    confianza={"valor": 0.95, "nivel": "alta", "motivo": "Saldo vencido registrado"},
    metricas=[{"nombre": "max_dias_vencido", "valor": g["max_dias_vencido"], "linea_base": 60, "unidad": "días", "umbral": "> 60 días", "query_id": q_dg}],
    evidence_refs=[q_dg], politica_refs=[{"codigo": "FIN-POL-004", "seccion": "4"}],
    detector={"detector_id": "cartera_vencida", "detector_version": "ejemplo-0"}, estado="nueva"))

json.dump({"aviso": "Datos de ejemplo generados con consultas reales sobre el dataset del kit al 2026-09-30. Los detectores reales los reemplazan.",
           "fecha_corte": CORTE, "alertas": alertas, "paquetes": [], "consultas": list(consultas.values())},
          open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PAQUETE_PRUEBA.parent.mkdir(parents=True, exist_ok=True)
json.dump(paquetes[0], open(PAQUETE_PRUEBA, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for a in alertas:
    print(a["alert_id"], a["tipo"], a["impacto"]["monto_cop"], "|", a["titulo"])
