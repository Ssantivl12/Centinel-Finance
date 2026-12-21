"""Features al cierre del origen y etiquetas posteriores; nunca ventanas centradas."""
from datetime import timedelta

import pandas as pd

from inventario.datos import CLAVES

VENTANAS = (7, 14, 30, 60, 90)
CATEGORICAS = ['sku', 'bodega_id', 'clase_abc_historica']
FEATURES = [*CATEGORICAS, 'inventario_origen', 'dias_historia', 'mes_origen', 'dia_origen',
    'dia_semana_origen', 'mes_objetivo', 'dias_periodo', 'horizonte', 'tendencia_7_30', 'tendencia_30_90',
    *[f'{campo}_{n}d' for n in VENTANAS for campo in ('demanda', 'salidas', 'entradas', 'ventas')]]
VERSION = 'inventario-global-directo-v1'


def periodos(corte, meses):
    """Primer periodo: mañana hasta fin de mes; después, meses naturales completos."""
    inicio = pd.Timestamp(corte).normalize() + timedelta(days=1)
    resultado = []
    for h in range(1, meses + 1):
        fin = inicio + pd.offsets.MonthEnd(0)
        resultado.append((h, inicio, fin))
        inicio = fin + timedelta(days=1)
    return resultado


def al_corte(diario, corte):
    corte = pd.Timestamp(corte)
    pasado = diario.loc[diario.fecha <= corte]
    hoy = pasado.loc[pasado.fecha == corte, [*CLAVES, 'existencia_final']].copy()
    if hoy.empty:
        raise ValueError('No hay inventario exactamente en la fecha de corte')
    hoy = hoy.rename(columns={'existencia_final': 'inventario_origen'}).set_index(CLAVES)
    inicios = pasado.groupby(CLAVES).fecha.min()
    hoy['dias_historia'] = (corte - inicios).dt.days + 1
    for n in VENTANAS:
        ventana = pasado.loc[pasado.fecha > corte - timedelta(days=n)]
        sumas = ventana.groupby(CLAVES)[['demanda', 'salidas', 'entradas', 'ventas_cop']].sum()
        for campo in ('demanda', 'salidas', 'entradas', 'ventas'):
            hoy[f'{campo}_{n}d'] = sumas['ventas_cop' if campo == 'ventas' else campo].reindex(hoy.index).fillna(0)
    hoy['tendencia_7_30'] = hoy.demanda_7d / 7 - hoy.demanda_30d / 30
    hoy['tendencia_30_90'] = hoy.demanda_30d / 30 - hoy.demanda_90d / 90
    ventas = hoy.groupby(level='sku').ventas_90d.sum().sort_values(ascending=False, kind='stable')
    proporcion_previa = (ventas.cumsum() - ventas) / ventas.sum() if ventas.sum() else ventas * 0 + 1
    abc = proporcion_previa.map(lambda p: 'A' if p < .8 else 'B' if p < .95 else 'C')
    hoy = hoy.reset_index()
    hoy['clase_abc_historica'] = hoy.sku.map(abc)
    hoy['mes_origen'], hoy['dia_origen'], hoy['dia_semana_origen'] = corte.month, corte.day, corte.dayofweek
    hoy['origen'] = corte
    return hoy


def filas_origen(diario, corte, meses, *, etiquetas=False):
    base = al_corte(diario, corte)
    filas = []
    for h, inicio, fin in periodos(corte, meses):
        if etiquetas and fin > diario.fecha.max():
            continue
        frame = base.copy()
        frame['inicio'], frame['fin'], frame['horizonte'] = inicio, fin, h
        frame['dias_periodo'], frame['mes_objetivo'] = (fin - inicio).days + 1, inicio.month
        if etiquetas:
            futuro = diario.loc[diario.fecha.between(inicio, fin)].groupby(CLAVES).demanda.sum()
            frame = frame.join(futuro.rename('real'), on=CLAVES)
            if frame.real.isna().any():
                raise ValueError('Etiqueta sin cobertura de datos')
            frame['objetivo_diario'] = frame.real / frame.dias_periodo
        filas.append(frame)
    return pd.concat(filas, ignore_index=True) if filas else pd.DataFrame()


def dataset(diario, meses, min_historia=90):
    inicio = diario.fecha.min() + timedelta(days=min_historia - 1)
    fin = diario.fecha.max() - pd.offsets.MonthEnd(1)
    origenes = sorted(set(pd.date_range(inicio, fin, freq='7D')) |
                       set(pd.date_range(inicio, fin, freq='ME')))
    partes = [filas_origen(diario, origen, meses, etiquetas=True) for origen in origenes]
    partes = [p.loc[p.dias_historia >= min_historia] for p in partes if not p.empty]
    if not partes:
        raise ValueError('Historia insuficiente: se necesitan 90 días de features y meses completos de etiquetas')
    return pd.concat(partes, ignore_index=True)
