"""Consultas con nombre: SQL fijo y parametrizado. El modelo nunca escribe SQL."""

import hashlib
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

import psycopg

from contratos.consulta import ConsultaRegistrada


@contextmanager
def conectar(url: str, limite_s: int = 10) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, connect_timeout=5, autocommit=True) as conexion:
        conexion.execute(f"SET statement_timeout = '{int(limite_s)}s'")
        yield conexion


def _valor(valor: Any) -> Any:
    if isinstance(valor, Decimal):
        return int(valor) if valor == valor.to_integral_value() else float(valor)
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    return valor


def ejecutar(conexion: psycopg.Connection, nombre: str, sql: str, parametros: dict[str, Any]) -> ConsultaRegistrada:
    inicio = time.perf_counter()
    cursor = conexion.execute(sql, parametros)
    columnas = [d.name for d in cursor.description]
    return registrada(nombre, sql, parametros, columnas, cursor.fetchall(), inicio)


def registrada(nombre: str, huella: str, parametros: dict[str, Any], columnas: list[str],
               filas: list[Any], inicio: float) -> ConsultaRegistrada:
    """Registra un resultado como evidencia. `huella` es el SQL, o lo que identifique el cálculo si es Python."""
    return ConsultaRegistrada(
        query_id=f"Q-{uuid.uuid4().hex[:8]}",
        nombre=nombre,
        parametros={k: _valor(v) for k, v in parametros.items()},
        fecha_corte=parametros["corte"],
        columnas=columnas,
        filas=[[_valor(v) for v in fila] for fila in filas],
        sql_hash=hashlib.sha256(" ".join(huella.split()).encode()).hexdigest()[:16],
        ejecutada_en=datetime.now(timezone.utc),
        duracion_ms=round((time.perf_counter() - inicio) * 1000),
    )


PAGOS_AL_CORTE = """
WITH diarios AS (
  SELECT factura_id, fecha_pago, sum(valor) AS valor
  FROM centinela.v_pagos WHERE fecha_pago <= %(corte)s GROUP BY factura_id, fecha_pago),
acumulados AS (
  SELECT *, sum(valor) OVER (PARTITION BY factura_id ORDER BY fecha_pago) AS acumulado
  FROM diarios),
pagos AS (
  SELECT a.factura_id, sum(a.valor) AS pagado,
         max(a.fecha_pago) FILTER (WHERE a.acumulado >= f.valor_total
                                   AND a.acumulado - a.valor < f.valor_total) AS fecha_pago,
         array_agg(a.fecha_pago ORDER BY a.fecha_pago) AS fechas,
         array_agg(a.valor ORDER BY a.fecha_pago) AS importes
  FROM acumulados a JOIN centinela.v_facturas f USING (factura_id)
  GROUP BY a.factura_id)
"""

TENDENCIA_DIAS_PAGO = PAGOS_AL_CORTE + """
SELECT to_char(date_trunc('month', f.fecha_factura), 'YYYY-MM') AS mes,
       round(avg(p.fecha_pago - f.fecha_factura), 1) AS dias_pago_prom,
       count(*) AS facturas_pagadas
FROM centinela.v_facturas f JOIN pagos p USING (factura_id)
WHERE f.cliente_id = %(cliente_id)s AND f.fecha_factura <= %(corte)s AND p.pagado >= f.valor_total
GROUP BY 1 ORDER BY 1
"""

ANTIGUEDAD_CARTERA = """
WITH pagado AS (
  SELECT factura_id, sum(valor) AS pagado FROM centinela.v_pagos WHERE fecha_pago <= %(corte)s GROUP BY 1)
SELECT CASE WHEN %(corte)s::date - f.fecha_vencimiento <= 0 THEN 'al_dia'
            WHEN %(corte)s::date - f.fecha_vencimiento <= 15 THEN '1_15'
            WHEN %(corte)s::date - f.fecha_vencimiento <= 30 THEN '16_30'
            WHEN %(corte)s::date - f.fecha_vencimiento <= 60 THEN '31_60'
            ELSE 'mas_60' END AS tramo,
       count(*) AS facturas,
       round(sum(f.valor_total - coalesce(p.pagado, 0)))::bigint AS saldo_cop
FROM centinela.v_facturas f LEFT JOIN pagado p USING (factura_id)
WHERE f.cliente_id = %(cliente_id)s AND f.fecha_factura <= %(corte)s
  AND f.valor_total > coalesce(p.pagado, 0)
GROUP BY 1 ORDER BY 1
"""

EXPOSICION_CLIENTE = """
WITH pagado AS (
  SELECT factura_id, sum(valor) AS pagado FROM centinela.v_pagos WHERE fecha_pago <= %(corte)s GROUP BY 1),
abiertas AS (
  SELECT f.cliente_id, f.fecha_vencimiento, f.valor_total - coalesce(p.pagado, 0) AS saldo
  FROM centinela.v_facturas f LEFT JOIN pagado p USING (factura_id)
  WHERE f.fecha_factura <= %(corte)s AND f.valor_total > coalesce(p.pagado, 0)),
por_cliente AS (
  SELECT cliente_id, sum(saldo) AS abierto,
         coalesce(sum(saldo) FILTER (WHERE fecha_vencimiento < %(corte)s), 0) AS vencido,
         max(%(corte)s::date - fecha_vencimiento) AS max_dias_vencido
  FROM abiertas GROUP BY 1)
SELECT c.cliente_id, c.segmento, c.plazo_dias, c.cupo_credito AS cupo_cop,
       round(pc.abierto)::bigint AS saldo_abierto_cop,
       round(pc.vencido)::bigint AS saldo_vencido_cop,
       pc.max_dias_vencido,
       round(100 * pc.vencido / nullif((SELECT sum(vencido) FROM por_cliente), 0), 1) AS pct_vencido_total,
       (SELECT max(fecha_factura) FROM centinela.v_facturas
        WHERE cliente_id = %(cliente_id)s AND fecha_factura <= %(corte)s) AS ultima_factura
FROM centinela.v_clientes_credito c JOIN por_cliente pc USING (cliente_id)
WHERE c.cliente_id = %(cliente_id)s
"""


def consultas_mora(conexion: psycopg.Connection, cliente_id: str, corte: date) -> list[ConsultaRegistrada]:
    parametros = {"cliente_id": cliente_id, "corte": corte}
    return [
        ejecutar(conexion, "tendencia_dias_pago", TENDENCIA_DIAS_PAGO, parametros),
        ejecutar(conexion, "antiguedad_cartera", ANTIGUEDAD_CARTERA, parametros),
        ejecutar(conexion, "exposicion_cliente", EXPOSICION_CLIENTE, parametros),
    ]
