"""Catálogo de consultas con nombre del módulo (plan, ADR-02). Ninguna consulta usa SQL libre.

Cada ejecución queda como ConsultaRegistrada (contrato 6.0): es la evidencia que citan la alerta,
el Decision Package y el verificador de cifras. Todas reciben la fecha de corte (reloj simulado) y
no leen datos posteriores a ella.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from contratos.consulta import ConsultaRegistrada
from precios.fuente import Fuente

TODOS = "*"


@dataclass(frozen=True)
class DefinicionConsulta:
    nombre: str
    descripcion: str
    sql: str
    redondeo: dict[str, int] = field(default_factory=dict)
    calcular: tuple[tuple[str, str], ...] = ()
    ocultar: tuple[str, ...] = ()
    orden: tuple[str, ...] = ()


CATALOGO: dict[str, DefinicionConsulta] = {}


def _def(nombre, descripcion, sql, redondeo=None, calcular=(), ocultar=(), orden=()):
    CATALOGO[nombre] = DefinicionConsulta(nombre, descripcion, " ".join(sql.split()), redondeo or {}, calcular, ocultar,
                                          orden)


_CORTE = "CAST(:corte AS DATE)"

_CTE_ALZAS = f"""
WITH pv AS (SELECT sku, precio_lista, fecha_vigencia,
                   row_number() OVER (PARTITION BY sku ORDER BY fecha_vigencia DESC) AS rn
            FROM v_lista_precios WHERE fecha_vigencia <= {_CORTE}),
p AS (SELECT sku, precio_lista, fecha_vigencia AS fecha_precio FROM pv WHERE rn = 1),
cb AS (SELECT c.sku, c.costo_unitario, row_number() OVER (PARTITION BY c.sku ORDER BY c.fecha_vigencia DESC) AS rn
       FROM v_costos_proveedor c JOIN p ON p.sku = c.sku WHERE c.fecha_vigencia <= p.fecha_precio),
ca AS (SELECT sku, costo_unitario, row_number() OVER (PARTITION BY sku ORDER BY fecha_vigencia DESC) AS rn
       FROM v_costos_proveedor WHERE fecha_vigencia <= {_CORTE}),
pos AS (SELECT sku, fecha_vigencia, costo_unitario,
               costo_unitario / lag(costo_unitario) OVER (PARTITION BY sku ORDER BY fecha_vigencia) - 1 AS salto
        FROM v_costos_proveedor WHERE fecha_vigencia <= {_CORTE}),
ag AS (SELECT pos.sku,
              min(CASE WHEN pos.costo_unitario > cb.costo_unitario * (1 + :umbral) THEN pos.fecha_vigencia END) AS fecha_alza,
              max(pos.salto) AS salto_max
       FROM pos JOIN p ON p.sku = pos.sku JOIN cb ON cb.sku = pos.sku AND cb.rn = 1
       WHERE pos.fecha_vigencia > p.fecha_precio GROUP BY pos.sku),
alz AS (SELECT pr.proveedor_id, p.sku, pr.nombre, pr.linea, p.precio_lista, p.fecha_precio,
               cb.costo_unitario AS costo_base, ca.costo_unitario AS costo_actual, ag.fecha_alza, ag.salto_max,
               m.margen_minimo_pct
        FROM p JOIN cb ON cb.sku = p.sku AND cb.rn = 1 JOIN ca ON ca.sku = p.sku AND ca.rn = 1
        JOIN ag ON ag.sku = p.sku JOIN v_productos pr ON pr.sku = p.sku
        JOIN v_margen_minimo_linea m ON m.linea = pr.linea
        WHERE ca.costo_unitario > cb.costo_unitario * (1 + :umbral)
          AND (:proveedor_id = '*' OR pr.proveedor_id = :proveedor_id))
"""

_def("alza_costo_sin_ajuste", "SKU cuyo costo subió más del umbral desde que se fijó el precio de lista vigente",
     _CTE_ALZAS + """
SELECT alz.proveedor_id, alz.sku, alz.nombre, alz.linea, alz.precio_lista, alz.fecha_precio, alz.costo_base,
       alz.costo_actual, 100 * (alz.costo_actual / alz.costo_base - 1) AS alza_pct, alz.fecha_alza,
       100 * alz.salto_max AS salto_max_pct, alz.margen_minimo_pct
FROM alz ORDER BY alz.proveedor_id, alz.sku""",
     redondeo={"alza_pct": 2, "salto_max_pct": 2, "costo_base": 0, "costo_actual": 0, "precio_lista": 0})

_def("margen_antes_y_despues_del_alza", "Margen de cada SKU con alza: 90 días antes del alza y desde el alza",
     _CTE_ALZAS + f"""
SELECT alz.sku, alz.fecha_alza,
       sum(CASE WHEN v.fecha < alz.fecha_alza THEN v.valor_neto ELSE 0 END) AS ventas_antes_cop,
       sum(CASE WHEN v.fecha < alz.fecha_alza THEN v.costo_total ELSE 0 END) AS costo_antes_cop,
       sum(CASE WHEN v.fecha >= alz.fecha_alza THEN v.cantidad ELSE 0 END) AS unidades_desde_alza,
       sum(CASE WHEN v.fecha >= alz.fecha_alza THEN v.valor_neto ELSE 0 END) AS ventas_desde_cop,
       sum(CASE WHEN v.fecha >= alz.fecha_alza THEN v.costo_total ELSE 0 END) AS costo_desde_cop,
       sum(CASE WHEN v.fecha >= alz.fecha_alza THEN v.costo_total - v.cantidad * alz.costo_base ELSE 0 END)
           AS margen_perdido_cop
FROM alz JOIN v_ventas v ON v.sku = alz.sku
WHERE v.fecha <= {_CORTE} AND v.fecha >= alz.fecha_alza - 90
GROUP BY alz.sku, alz.fecha_alza ORDER BY alz.sku""",
     redondeo={"margen_perdido_cop": 0, "margen_antes_pct": 2, "margen_desde_alza_pct": 2},
     calcular=(("margen_antes_pct", "100 * (1 - costo_antes_cop / ventas_antes_cop) if ventas_antes_cop else None"),
               ("margen_desde_alza_pct", "100 * (1 - costo_desde_cop / ventas_desde_cop) if ventas_desde_cop else None")),
     ocultar=("ventas_antes_cop", "costo_antes_cop", "ventas_desde_cop", "costo_desde_cop"))

_def("historial_costos_proveedor", "Vigencias de costo de los SKU en los últimos 120 días", f"""
SELECT c.sku, c.proveedor_id, c.fecha_vigencia, c.costo_unitario FROM v_costos_proveedor c
WHERE strpos(',' || :skus || ',', ',' || c.sku || ',') > 0
  AND c.fecha_vigencia <= {_CORTE} AND c.fecha_vigencia > {_CORTE} - 120
ORDER BY c.sku, c.fecha_vigencia""", redondeo={"costo_unitario": 0})

_def("margen_semanal_linea", "Margen bruto semanal de la línea (últimas 16 semanas)", f"""
SELECT CAST(date_trunc('week', fecha) AS DATE) AS semana, sum(valor_neto) AS ventas_cop, sum(costo_total) AS costo_cop
FROM v_ventas WHERE linea = :linea AND fecha <= {_CORTE} AND fecha > {_CORTE} - 112
GROUP BY 1 ORDER BY 1""",
     redondeo={"margen_pct": 2, "ventas_cop": 0},
     calcular=(("margen_pct", "100 * (1 - costo_cop / ventas_cop) if ventas_cop else None"),),
     orden=("semana", "margen_pct", "ventas_cop"))

_def("margen_linea_ventanas", "Margen de la línea: últimas 4 semanas vs. las 8 previas, y su mínimo", f"""
SELECT :linea AS linea,
       sum(CASE WHEN fecha > {_CORTE} - 28 THEN valor_neto ELSE 0 END) AS ventas_recientes_cop,
       sum(CASE WHEN fecha > {_CORTE} - 28 THEN costo_total ELSE 0 END) AS costo_r,
       sum(CASE WHEN fecha <= {_CORTE} - 28 THEN valor_neto ELSE 0 END) AS ventas_b,
       sum(CASE WHEN fecha <= {_CORTE} - 28 THEN costo_total ELSE 0 END) AS costo_b,
       (SELECT margen_minimo_pct FROM v_margen_minimo_linea WHERE linea = :linea) AS margen_minimo_pct
FROM v_ventas WHERE linea = :linea AND fecha <= {_CORTE} AND fecha > {_CORTE} - 84""",
     redondeo={"margen_reciente_pct": 2, "margen_previo_pct": 2, "ventas_recientes_cop": 0},
     calcular=(("margen_reciente_pct", "100 * (1 - costo_r / ventas_recientes_cop) if ventas_recientes_cop else None"),
               ("margen_previo_pct", "100 * (1 - costo_b / ventas_b) if ventas_b else None")),
     ocultar=("costo_r", "ventas_b", "costo_b"))

_def("margen_skus_linea_ventanas", "Margen por SKU de la línea: últimas 4 semanas vs. las 8 previas", f"""
SELECT sku,
       sum(CASE WHEN fecha > {_CORTE} - 28 THEN valor_neto ELSE 0 END) AS ventas_recientes_cop,
       sum(CASE WHEN fecha > {_CORTE} - 28 THEN costo_total ELSE 0 END) AS costo_r,
       sum(CASE WHEN fecha <= {_CORTE} - 28 THEN valor_neto ELSE 0 END) AS ventas_b,
       sum(CASE WHEN fecha <= {_CORTE} - 28 THEN costo_total ELSE 0 END) AS costo_b
FROM v_ventas WHERE linea = :linea AND fecha <= {_CORTE} AND fecha > {_CORTE} - 84
GROUP BY sku ORDER BY sku""",
     redondeo={"margen_reciente_pct": 2, "margen_previo_pct": 2, "ventas_recientes_cop": 0},
     calcular=(("margen_reciente_pct", "100 * (1 - costo_r / ventas_recientes_cop) if ventas_recientes_cop else None"),
               ("margen_previo_pct", "100 * (1 - costo_b / ventas_b) if ventas_b else None")),
     ocultar=("costo_r", "ventas_b", "costo_b"))

_def("mezcla_segmentos_sku", "Unidades y descuento promedio ponderado del SKU por segmento", f"""
SELECT segmento, count(*) AS lineas, sum(cantidad) AS unidades,
       sum(descuento_pct * cantidad) / sum(cantidad) AS descuento_prom_pct
FROM v_ventas WHERE sku = :sku AND fecha <= {_CORTE} AND fecha > {_CORTE} - CAST(:dias AS INTEGER)
GROUP BY segmento ORDER BY segmento""", redondeo={"descuento_prom_pct": 2})

_def("ventas_linea_para_elasticidad", "Líneas de pedido de la línea con su precio neto (entrada del modelo)", f"""
SELECT sku, segmento, CAST(date_trunc('month', fecha) AS DATE) AS mes, cantidad,
       precio_unitario * (1 - descuento_pct / 100) AS precio_neto
FROM v_ventas WHERE linea = :linea AND fecha <= {_CORTE} AND cantidad > 0 ORDER BY sku, mes""",
     redondeo={"precio_neto": 2})

_def("topes_y_margenes", "Topes de descuento por segmento (COM-POL-002 §2)", """
SELECT segmento, tope_descuento_pct FROM v_topes_descuento ORDER BY segmento""")

_def("descuentos_fuera_politica_semana", "Líneas sobre el tope sin aprobación especial, por vendedor y semana", f"""
SELECT v.vendedor_id, CAST(date_trunc('week', v.fecha) AS DATE) AS semana, count(*) AS lineas,
       sum(v.cantidad * v.precio_unitario * (v.descuento_pct - t.tope_descuento_pct) / 100) AS descuento_en_exceso_cop,
       avg(v.descuento_pct) AS descuento_prom_pct, count(DISTINCT v.cliente_id) AS clientes, min(v.fecha) AS primera_linea
FROM v_ventas v JOIN v_topes_descuento t ON t.segmento = v.segmento
WHERE v.descuento_pct > t.tope_descuento_pct AND v.aprobacion_especial = 'N' AND v.fecha <= {_CORTE}
  AND (:vendedor_id = '*' OR v.vendedor_id = :vendedor_id)
GROUP BY 1, 2 ORDER BY 1, 2""", redondeo={"descuento_en_exceso_cop": 0, "descuento_prom_pct": 2})

_def("margen_vendedor_con_topes", "Margen del vendedor en el periodo y el que tendría respetando los topes", f"""
SELECT v.vendedor_id, count(*) AS lineas, sum(v.valor_neto) AS ventas_cop, sum(v.costo_total) AS costo_cop,
       sum(v.cantidad * v.precio_unitario * (1 - (CASE WHEN v.descuento_pct > t.tope_descuento_pct
           AND v.aprobacion_especial = 'N' THEN t.tope_descuento_pct ELSE v.descuento_pct END) / 100)) AS ventas_con_tope_cop
FROM v_ventas v JOIN v_topes_descuento t ON t.segmento = v.segmento
WHERE v.vendedor_id = :vendedor_id AND v.fecha >= CAST(:desde AS DATE) AND v.fecha <= {_CORTE}
GROUP BY v.vendedor_id""",
     redondeo={"ventas_cop": 0, "ventas_con_tope_cop": 0, "margen_pct": 2, "margen_con_tope_pct": 2},
     calcular=(("margen_pct", "100 * (1 - costo_cop / ventas_cop)"),
               ("margen_con_tope_pct", "100 * (1 - costo_cop / ventas_con_tope_cop)")),
     ocultar=("costo_cop",))

_def("precio_vs_lista", "Líneas vendidas a un precio unitario distinto al precio de lista", f"""
SELECT v.sku, pr.nombre, pr.linea, pr.proveedor_id, count(*) AS lineas, min(v.fecha) AS desde, max(v.fecha) AS hasta,
       avg(v.precio_unitario / v.precio_lista - 1) * 100 AS pct_vs_lista, count(DISTINCT v.vendedor_id) AS vendedores,
       count(DISTINCT v.cliente_id) AS clientes, sum(v.cantidad * (v.precio_lista - v.precio_unitario)) AS diferencia_cop,
       sum(CASE WHEN v.valor_neto < v.costo_total THEN 1 ELSE 0 END) AS lineas_bajo_costo,
       sum(CASE WHEN v.valor_neto < v.costo_total THEN v.costo_total - v.valor_neto ELSE 0 END) AS perdida_bajo_costo_cop
FROM v_ventas v JOIN v_productos pr ON pr.sku = v.sku
WHERE v.precio_unitario <> v.precio_lista AND v.fecha <= {_CORTE} AND v.fecha > {_CORTE} - CAST(:dias AS INTEGER)
  AND (:sku = '*' OR v.sku = :sku)
GROUP BY 1, 2, 3, 4 ORDER BY diferencia_cop DESC""",
     redondeo={"pct_vs_lista": 2, "diferencia_cop": 0, "perdida_bajo_costo_cop": 0})

_def("lista_precios_sku", "Vigencias del precio de lista del SKU", f"""
SELECT sku, fecha_vigencia, precio_lista FROM v_lista_precios WHERE sku = :sku AND fecha_vigencia <= {_CORTE}
ORDER BY fecha_vigencia""", redondeo={"precio_lista": 0})

_def("venta_bajo_costo", "Líneas con valor neto menor al costo, por SKU, vendedor y causa", f"""
SELECT v.sku, pr.proveedor_id, v.vendedor_id,
       CASE WHEN v.precio_unitario <> v.precio_lista THEN 'precio_distinto_a_lista'
            WHEN v.descuento_pct > t.tope_descuento_pct AND v.aprobacion_especial = 'N' THEN 'descuento_sobre_tope'
            ELSE 'costo_sobre_precio' END AS causa,
       count(*) AS lineas, sum(v.costo_total - v.valor_neto) AS perdida_cop, min(v.fecha) AS desde, max(v.fecha) AS hasta
FROM v_ventas v JOIN v_topes_descuento t ON t.segmento = v.segmento JOIN v_productos pr ON pr.sku = v.sku
WHERE v.valor_neto < v.costo_total AND v.fecha <= {_CORTE} AND v.fecha > {_CORTE} - CAST(:dias AS INTEGER)
GROUP BY 1, 2, 3, 4 ORDER BY perdida_cop DESC""", redondeo={"perdida_cop": 0})

_def("precio_y_costo_sku", "Precio de lista vigente del SKU, costo cuando se fijó y costo actual", f"""
WITH pv AS (SELECT precio_lista, fecha_vigencia, row_number() OVER (ORDER BY fecha_vigencia DESC) AS rn
            FROM v_lista_precios WHERE sku = :sku AND fecha_vigencia <= {_CORTE}),
c AS (SELECT fecha_vigencia, costo_unitario FROM v_costos_proveedor WHERE sku = :sku AND fecha_vigencia <= {_CORTE})
SELECT :sku AS sku, pv.precio_lista, pv.fecha_vigencia AS fecha_precio,
       (SELECT costo_unitario FROM c WHERE c.fecha_vigencia <= pv.fecha_vigencia ORDER BY c.fecha_vigencia DESC LIMIT 1)
           AS costo_base,
       (SELECT costo_unitario FROM c ORDER BY c.fecha_vigencia DESC LIMIT 1) AS costo_actual
FROM pv WHERE pv.rn = 1""", redondeo={"precio_lista": 0, "costo_base": 0, "costo_actual": 0})

_def("vendedor", "Región del vendedor (sin nombre: se enmascara)", """
SELECT vendedor_id, region FROM v_vendedores WHERE vendedor_id = :vendedor_id""")

_def("producto", "Datos del SKU", """
SELECT p.sku, p.nombre, p.linea, p.proveedor_id, p.clase_abc, m.margen_minimo_pct
FROM v_productos p JOIN v_margen_minimo_linea m ON m.linea = p.linea WHERE p.sku = :sku""")


def _valor(x: Any) -> Any:
    if isinstance(x, Decimal):
        return float(x)
    if isinstance(x, datetime):
        return x.date().isoformat()
    if isinstance(x, date):
        return x.isoformat()
    if hasattr(x, "item"):
        return x.item()
    return x


def _redondear(v: Any, dec: int | None) -> Any:
    if dec is None or v is None or not isinstance(v, (int, float)):
        return v
    return int(round(v)) if dec == 0 else round(float(v), dec)


@dataclass
class Resultado:
    consulta: ConsultaRegistrada
    filas: list[dict[str, Any]]


class Registro:
    """Ejecuta consultas del catálogo contra una fuente y guarda cada ejecución registrada."""

    def __init__(self, fuente: Fuente):
        self.fuente = fuente
        self.consultas: dict[str, ConsultaRegistrada] = {}

    def ejecutar(self, nombre: str, corte: date, max_filas: int = 500, **parametros) -> Resultado:
        if nombre not in CATALOGO:
            raise KeyError(f"Consulta no permitida: {nombre}")
        d = CATALOGO[nombre]
        p = {"corte": corte, **parametros}
        t0 = time.perf_counter()
        cols, crudas = self.fuente.ejecutar(d.sql, p)
        duracion = int((time.perf_counter() - t0) * 1000)
        filas = []
        for fila in crudas:
            r = {c: _valor(v) for c, v in zip(cols, fila)}
            for col, expr in d.calcular:
                r[col] = eval(expr, {}, dict(r))
            filas.append({c: _redondear(v, d.redondeo.get(c)) for c, v in r.items()})
        columnas = list(d.orden) or [c for c in list(cols) + [c for c, _ in d.calcular] if c not in d.ocultar]
        visibles = [[f[c] for c in columnas] for f in filas]
        params_publicos = {k: _valor(v) for k, v in parametros.items()}
        firma = json.dumps({"n": nombre, "p": params_publicos, "c": corte.isoformat()}, sort_keys=True)
        consulta = ConsultaRegistrada(
            query_id="QP-" + hashlib.sha1(firma.encode()).hexdigest()[:8],
            nombre=nombre, parametros=params_publicos, fecha_corte=corte, columnas=columnas,
            filas=visibles[:max_filas], recortado=len(visibles) > max_filas,
            sql_hash=hashlib.sha256(d.sql.encode()).hexdigest()[:16],
            ejecutada_en=datetime.now(timezone.utc), duracion_ms=duracion)
        self.consultas[consulta.query_id] = consulta
        return Resultado(consulta, filas)

    def registrar_calculo(self, nombre: str, corte: date, parametros: dict[str, Any], columnas: list[str],
                          filas: list[list[Any]], formula_id: str) -> ConsultaRegistrada:
        """Registra un cálculo de Python (motor de impacto) con el mismo formato que una consulta, para que
        sus cifras sean citables y el verificador las encuentre. `sql_hash` es la huella de la fórmula."""
        params = {k: _valor(v) for k, v in parametros.items()}
        firma = json.dumps({"n": nombre, "p": params, "c": corte.isoformat(), "f": formula_id}, sort_keys=True,
                           default=str)
        consulta = ConsultaRegistrada(
            query_id="QP-" + hashlib.sha1(firma.encode()).hexdigest()[:8], nombre=nombre, parametros=params,
            fecha_corte=corte, columnas=columnas, filas=[[_valor(v) for v in f] for f in filas], recortado=False,
            sql_hash=hashlib.sha256(formula_id.encode()).hexdigest()[:16], ejecutada_en=datetime.now(timezone.utc))
        self.consultas[consulta.query_id] = consulta
        return consulta
