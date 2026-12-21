"""Vigía: detección determinística sobre las vistas al día simulado (plan, sección 8; ADR-01)."""

import os
from collections.abc import Callable
from datetime import date, timedelta

import psycopg

from agentes.consultas import conectar
from contratos.alerta import Alerta, TipoAlerta
from datos.clientes import fuente_configurada
from vigia.cartera import detectar_cartera
from vigia.deteccion import Deteccion
from vigia.mora import detectar_mora
from vigia.resultados import VERIFICADORES, VERIFICADORES_SNAPSHOT, Revision

DETECTORES = {TipoAlerta.mora_creciente: detectar_mora, TipoAlerta.cartera_vencida: detectar_cartera}

Vigia = Callable[[date], list[Deteccion]]
Monitor = Callable[[Alerta, date, int], Revision | None]


class DatosNoDisponibles(Exception):
    pass


def vigia_postgres(url: str) -> Vigia:
    def revisar(corte: date) -> list[Deteccion]:
        try:
            with conectar(url) as conexion:
                return [d for detectar in DETECTORES.values() for d in detectar(conexion, corte)]
        except psycopg.Error as error:
            raise DatosNoDisponibles(f"No se pudo consultar la base de datos ({error.__class__.__name__})") from error
    return revisar


def monitor_postgres(url: str) -> Monitor:
    def verificar(alerta: Alerta, ejecucion: date, horizonte: int) -> Revision | None:
        verificador = VERIFICADORES.get(alerta.tipo)
        if verificador is None:
            return None
        try:
            with conectar(url) as conexion:
                return verificador(conexion, alerta, ejecucion, horizonte)
        except psycopg.Error as error:
            raise DatosNoDisponibles(f"No se pudo consultar la base de datos ({error.__class__.__name__})") from error
    return verificar


def crear_vigia() -> Vigia | None:
    """Sin base de datos no hay Vigía: el reloj avanza sin detectar."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        return None
    from agentes.politicas import FIN_POL_004, vigentes
    detectar = vigia_postgres(url)

    def revisar(corte: date) -> list[Deteccion]:
        return detectar(corte) if vigentes(FIN_POL_004, corte) else []

    return revisar


def monitor_snapshot(fuente: Callable) -> Monitor:
    def verificar(alerta: Alerta, ejecucion: date, horizonte: int) -> Revision | None:
        verificador = VERIFICADORES_SNAPSHOT.get(alerta.tipo)
        if verificador is None:
            return None
        try:
            datos = fuente(ejecucion + timedelta(days=horizonte))
        except psycopg.Error as error:
            raise DatosNoDisponibles(f"No se pudo consultar la base de datos ({error.__class__.__name__})") from error
        return verificador(datos, alerta, ejecucion, horizonte)
    return verificar


def crear_monitor() -> Monitor | None:
    """Un solo monitor: cada tipo de alerta usa su verificador y su fuente (SQL para cartera, snapshot para churn).
    Sin la fuente que necesita un tipo, sus alertas ejecutadas quedan en ese estado."""
    url, fuente = os.environ.get("DATABASE_URL"), fuente_configurada()
    sql = monitor_postgres(url) if url else None
    snapshot = monitor_snapshot(fuente) if fuente else None
    if sql is None and snapshot is None:
        return None

    def verificar(alerta: Alerta, ejecucion: date, horizonte: int) -> Revision | None:
        monitor = snapshot if alerta.tipo in VERIFICADORES_SNAPSHOT else sql
        return monitor(alerta, ejecucion, horizonte) if monitor else None
    return verificar
