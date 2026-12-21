"""Carga explícita del artefacto y de la fuente configurada; sin entrenar en una petición."""
import os
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from contratos.pricing import SolicitudPricing
from pricing.datos import DatosInsuficientes, cargar_csv, cargar_postgres, panel_diario
from pricing.modelo import ModeloDemanda
from pricing.optimizador import simular

MODELOS_DEFAULT = Path(__file__).resolve().parents[1]/'artifacts'/'pricing'


def _cargar(corte: date):
    if os.getenv('CENTINELA_DATOS') == 'csv' and os.getenv('KIT_DIR'):
        return cargar_csv(Path(os.environ['KIT_DIR']), corte)
    if os.getenv('DATABASE_URL'):
        return cargar_postgres(os.environ['DATABASE_URL'], corte)
    raise DatosInsuficientes('Configure DATABASE_URL o CENTINELA_DATOS=csv con KIT_DIR')


def simular_configurado(solicitud):
    raiz = Path(os.getenv('PRICING_MODEL_DIR', str(MODELOS_DEFAULT)))
    modelo = ModeloDemanda.para_corte(raiz,solicitud.fecha_corte)
    datos = _cargar(solicitud.fecha_corte)
    return simular(datos,panel_diario(datos),modelo,solicitud)


@lru_cache(maxsize=2)
def _datos_y_panel(corte: date, fuente: tuple):
    datos = _cargar(corte)
    return datos, panel_diario(datos)


def simular_alza(sku: str, fecha_alza: date, nuevo_costo: float, **opciones):
    """Simulación de un alza ya ocurrida, vista desde el día anterior: costo previo frente al nuevo.

    La API solo simula al corte del reloj; para un alza vigente ese corte ya trae el costo nuevo y la
    comparación quedaría en cero. El panel se arma una vez por corte y fuente.
    """
    corte = fecha_alza-timedelta(days=1)
    raiz = Path(os.getenv('PRICING_MODEL_DIR', str(MODELOS_DEFAULT)))
    modelo = ModeloDemanda.para_corte(raiz, corte)
    fuente = (os.getenv('CENTINELA_DATOS'), os.getenv('KIT_DIR'), os.getenv('DATABASE_URL'))
    datos, panel = _datos_y_panel(corte, fuente)
    return simular(datos, panel, modelo, SolicitudPricing(sku=sku, nuevo_costo=nuevo_costo, fecha_corte=corte, **opciones))
