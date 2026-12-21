"""Fuente de datos de solo lectura para las consultas con nombre.

- Postgres (DATABASE_URL): el rol `centinela_ro` solo lee vistas `v_*`; las vistas que este módulo
  necesita además de las del kit están en `infra/db/02_vistas_precios.sql`.
- DuckDB sobre los CSV del kit (KIT_DIR): para desarrollo y pruebas sin Docker. Crea vistas con los
  mismos nombres y columnas, así el mismo SQL corre en ambos motores.

El SQL se escribe con parámetros `:nombre` y solo con funciones comunes a los dos motores.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

_PARAM = re.compile(r"(?<![:\w]):([a-z_][a-z0-9_]*)")


class Fuente(Protocol):
    motor: str

    def ejecutar(self, sql: str, parametros: dict[str, Any]) -> tuple[list[str], list[tuple]]: ...


class FuenteDuckDB:
    motor = "duckdb"

    def __init__(self, kit_dir: str | Path):
        import duckdb

        csv = Path(kit_dir) / "datos" / "csv"
        if not csv.is_dir():
            raise FileNotFoundError(f"No se encontró {csv}. Defina KIT_DIR con la carpeta Kit_Equipos.")
        self.con = duckdb.connect()
        for f in sorted(csv.glob("*.csv")):
            self.con.execute(f"CREATE TABLE {f.stem} AS SELECT * FROM read_csv_auto('{f.as_posix()}')")
        self.con.execute(_VISTAS_DUCKDB)

    def ejecutar(self, sql: str, parametros: dict[str, Any]) -> tuple[list[str], list[tuple]]:
        usados = set(_PARAM.findall(sql))
        r = self.con.execute(_PARAM.sub(r"$\1", sql), {k: v for k, v in parametros.items() if k in usados})
        return [d[0] for d in r.description], r.fetchall()


class FuentePostgres:
    motor = "postgres"

    def __init__(self, dsn: str):
        import psycopg

        self.con = psycopg.connect(dsn, autocommit=True, options="-c search_path=centinela")
        self.con.read_only = True

    def ejecutar(self, sql: str, parametros: dict[str, Any]) -> tuple[list[str], list[tuple]]:
        usados = set(_PARAM.findall(sql))
        with self.con.cursor() as cur:
            cur.execute(_PARAM.sub(r"%(\1)s", sql), {k: v for k, v in parametros.items() if k in usados})
            return [d.name for d in cur.description], cur.fetchall()


@lru_cache(maxsize=4)
def fuente_por_defecto(dsn: str | None = None, kit_dir: str | None = None) -> Fuente:
    """DATABASE_URL si existe; si no, los CSV del kit en KIT_DIR (por defecto ../data/Kit_Equipos)."""
    dsn = dsn or os.environ.get("DATABASE_URL")
    if dsn:
        return FuentePostgres(dsn)
    return FuenteDuckDB(kit_dir or os.environ.get("KIT_DIR", Path(__file__).resolve().parents[2] / "data" / "Kit_Equipos"))


_VISTAS_DUCKDB = """
CREATE VIEW v_ventas AS
SELECT p.pedido_id, p.fecha, p.cliente_id, c.segmento, p.vendedor_id, p.ciudad, c.region, d.linea_n, d.sku,
       pr.linea, d.cantidad, d.precio_lista, d.precio_unitario, d.descuento_pct, d.aprobacion_especial, d.valor_neto,
       d.cantidad * d.costo_unitario AS costo_total, d.valor_neto - d.cantidad * d.costo_unitario AS margen_bruto, p.estado
FROM pedidos p JOIN pedidos_detalle d USING (pedido_id) JOIN clientes c USING (cliente_id) JOIN productos pr USING (sku)
WHERE p.estado <> 'Cancelado';
CREATE VIEW v_productos AS SELECT sku, nombre, linea, proveedor_id, clase_abc FROM productos;
CREATE VIEW v_costos_proveedor AS SELECT sku, proveedor_id, fecha_vigencia, costo_unitario FROM costos_proveedor;
CREATE VIEW v_lista_precios AS SELECT sku, fecha_vigencia, precio_lista FROM lista_precios;
CREATE VIEW v_vendedores AS SELECT vendedor_id, region FROM vendedores;
CREATE VIEW v_topes_descuento AS SELECT segmento, tope_descuento_pct FROM ref_topes_descuento;
CREATE VIEW v_margen_minimo_linea AS SELECT linea, margen_minimo_pct FROM ref_margen_minimo_linea;
"""
