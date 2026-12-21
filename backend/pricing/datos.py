"""Panel diario completo, precios vigentes y censura por falta de inventario."""
from dataclasses import dataclass
from datetime import date
from pathlib import Path
import hashlib

import numpy as np
import pandas as pd

from agentes.consultas import conectar
from datos.clientes import BODEGAS

TABLAS = ('costos_proveedor', 'lista_precios', 'pedidos', 'pedidos_detalle', 'productos',
          'clientes', 'inventario_diario', 'ref_margen_minimo_linea')
SEGMENTOS = ('Grandes superficies', 'Mayoristas', 'Minoristas', 'Institucional')
CANALES = ('Asesor en campo', 'Televenta', 'Portal B2B')
CATEGORICAS = ['sku', 'bodega_id', 'linea', 'clase_abc', 'proveedor_id']
MIX = [f'segmento_{i}' for i in range(len(SEGMENTOS))] + [f'canal_{i}' for i in range(len(CANALES))]
FEATURES = CATEGORICAS + ['precio_indice', 'log_lista_referencia', 'dia_semana', 'mes',
    'dia_mes', 'tendencia_dias', 'media_7d', 'media_28d', 'descuento_28d', *[f'{x}_28d' for x in MIX]]
VERSION = 'pricing-diario-2'


class DatosInsuficientes(ValueError):
    pass


@dataclass
class DatosPricing:
    corte: date
    tablas: dict[str, pd.DataFrame]

    def __post_init__(self):
        self.tablas = {k: v.copy() for k, v in self.tablas.items()}
        for nombre, campo in [('pedidos','fecha'), ('clientes','fecha_alta'),
                ('inventario_diario','fecha'), ('costos_proveedor','fecha_vigencia'),
                ('lista_precios','fecha_vigencia')]:
            t = self.tablas[nombre]
            t[campo] = pd.to_datetime(t[campo]).astype('datetime64[ns]')
            self.tablas[nombre] = t[t[campo] <= pd.Timestamp(self.corte)].copy()
        ids = self.tablas['pedidos']['pedido_id']
        self.tablas['pedidos_detalle'] = self.tablas['pedidos_detalle'].loc[
            lambda d: d.pedido_id.isin(ids)].copy()
        for nombre in ('clientes', 'productos'):
            self.tablas[nombre] = self.tablas[nombre].drop(columns=['nombre'], errors='ignore')

    @property
    def huella(self):
        h = hashlib.sha256(VERSION.encode())
        for nombre in TABLAS:
            t = self.tablas[nombre].sort_index(axis=1)
            rows = pd.util.hash_pandas_object(t, index=False).to_numpy()
            h.update(nombre.encode()); h.update(np.sort(rows).tobytes())
        return h.hexdigest()


def cargar_csv(kit: Path, corte: date):
    return DatosPricing(corte, {n: pd.read_csv(kit/'datos'/'csv'/f'{n}.csv') for n in TABLAS})


def cargar_postgres(url: str, corte: date):
    campos = {'costos_proveedor':'fecha_vigencia', 'lista_precios':'fecha_vigencia',
              'pedidos':'fecha', 'clientes':'fecha_alta', 'inventario_diario':'fecha'}
    tablas = {}
    with conectar(url) as c:
        for nombre in TABLAS:
            sql = f'SELECT * FROM centinela.v_pricing_{nombre}'
            if nombre in campos:
                sql += f' WHERE {campos[nombre]} <= %s'
            elif nombre == 'pedidos_detalle':
                sql += ' WHERE pedido_id IN (SELECT pedido_id FROM centinela.v_pricing_pedidos WHERE fecha <= %s)'
            cur = c.execute(sql, (corte,) if nombre in campos or nombre == 'pedidos_detalle' else ())
            tablas[nombre] = pd.DataFrame(cur.fetchall(), columns=[d.name for d in cur.description])
    return DatosPricing(corte, tablas)


def _vigencias(panel, tabla, valor, salida):
    derecha = tabla[['sku', 'fecha_vigencia', valor]].copy()
    derecha[valor] = pd.to_numeric(derecha[valor])
    if derecha.duplicated(['sku','fecha_vigencia']).any():
        raise DatosInsuficientes('Vigencias duplicadas por SKU y fecha')
    return pd.merge_asof(panel.sort_values('fecha'), derecha.sort_values('fecha_vigencia'),
        left_on='fecha', right_on='fecha_vigencia', by='sku', direction='backward') \
        .drop(columns='fecha_vigencia').rename(columns={valor:salida})


def _descuento_previo(lineas, skus, dias):
    """Descuento del SKU (todas las bodegas) en los 28 días previos, sin el día en curso.

    Es el descuento que el cliente espera antes de comprar: igual para días con y sin venta,
    de modo que el precio no delata si hubo pedido. Respaldo: historial del SKU, luego global.
    """
    idx = pd.MultiIndex.from_product([skus, dias], names=['sku', 'fecha'])
    d = lineas.groupby(['sku','fecha'])[['bruto','valor_neto']].sum().reindex(idx, fill_value=0).reset_index()
    g = d.groupby('sku', sort=False)
    for col in ('bruto', 'valor_neto'):
        d[f'{col}_28'] = g[col].transform(lambda x: x.shift().rolling(28, min_periods=1).sum())
        d[f'{col}_acum'] = g[col].transform(lambda x: x.shift().cumsum())
    total = d.groupby('fecha')[['bruto_28','valor_neto_28']].transform('sum')
    d['descuento_28d'] = (1-d.valor_neto_28/d.bruto_28.replace(0, np.nan)) \
        .fillna(1-d.valor_neto_acum/d.bruto_acum.replace(0, np.nan)) \
        .fillna(1-total.valor_neto_28/total.bruto_28.replace(0, np.nan)).clip(0, .99)
    return d[['sku','fecha','descuento_28d']]


def panel_diario(datos: DatosPricing):
    t = datos.tablas
    inventario = t['inventario_diario']
    if inventario.empty:
        raise DatosInsuficientes('No hay historial de inventario al corte')
    if inventario.duplicated(['sku','bodega_id','fecha']).any():
        raise DatosInsuficientes('Inventario duplicado por SKU, bodega y fecha')
    skus = sorted(t['productos'].sku.unique()); bodegas = sorted(inventario.bodega_id.unique())
    dias = pd.date_range(inventario.fecha.min(), datos.corte)
    panel = pd.MultiIndex.from_product([skus,bodegas,dias], names=['sku','bodega_id','fecha']).to_frame(index=False)
    panel = panel.merge(inventario, on=['sku','bodega_id','fecha'], how='left', validate='one_to_one')
    for col in ['existencia_inicial', 'existencia_final']:
        panel[col] = pd.to_numeric(panel[col])
    panel['stock_conocido'] = panel[['existencia_inicial','existencia_final']].notna().all(axis=1)
    panel['censurado_stock'] = ~panel.stock_conocido | (panel.existencia_inicial <= 0) | (panel.existencia_final <= 0)

    pedidos = t['pedidos'].loc[lambda x: x.estado != 'Cancelado'].copy()
    pedidos['bodega_id'] = pedidos.ciudad.map(BODEGAS)
    if pedidos.bodega_id.isna().any():
        raise DatosInsuficientes('Hay ciudades sin bodega inferida; complete el mapeo antes de entrenar')
    pedidos = pedidos.merge(t['clientes'][['cliente_id','segmento']], on='cliente_id', validate='many_to_one')
    lineas = t['pedidos_detalle'].merge(pedidos, on='pedido_id', validate='many_to_one')
    for col in ('cantidad','valor_neto','precio_lista','costo_unitario'):
        lineas[col] = pd.to_numeric(lineas[col])
    if (lineas.cantidad <= 0).any() or (lineas.valor_neto <= 0).any():
        raise DatosInsuficientes('Cantidades y ventas netas deben ser positivas')
    lineas['bruto'] = lineas.cantidad*lineas.precio_lista
    lineas['costo_vendido'] = lineas.cantidad*lineas.costo_unitario
    for i, segmento in enumerate(SEGMENTOS):
        lineas[f'segmento_{i}'] = lineas.cantidad.where(lineas.segmento == segmento, 0)
    for i, canal in enumerate(CANALES):
        lineas[f'canal_{i}'] = lineas.cantidad.where(lineas.canal == canal, 0)
    sumas = ['cantidad','valor_neto','bruto','costo_vendido',*MIX]
    ventas = lineas.groupby(['sku','bodega_id','fecha'])[sumas].sum().reset_index()
    panel = panel.merge(ventas, on=['sku','bodega_id','fecha'], how='left', validate='one_to_one')
    panel[sumas] = panel[sumas].fillna(0)
    panel = panel.merge(t['productos'][['sku','linea','clase_abc','proveedor_id']], on='sku', validate='many_to_one')
    panel = _vigencias(panel, t['lista_precios'], 'precio_lista', 'lista_vigente')
    panel = _vigencias(panel, t['costos_proveedor'], 'costo_unitario', 'costo_vigente')
    referencia = t['lista_precios'].sort_values('fecha_vigencia').groupby('sku').precio_lista.first()
    panel['lista_referencia'] = panel.sku.map(pd.to_numeric(referencia))
    panel = panel.merge(_descuento_previo(lineas, skus, dias), on=['sku','fecha'], how='left', validate='many_to_one')
    panel = panel.sort_values(['sku','bodega_id','fecha']).reset_index(drop=True)
    panel['demanda_observable'] = panel.cantidad.mask(panel.censurado_stock)
    grupos = panel.groupby(['sku','bodega_id'], sort=False)
    for n in (7,28):
        panel[f'media_{n}d'] = grupos.demanda_observable.transform(lambda x: x.shift().rolling(n,min_periods=1).mean())
    panel['dias_observables_previos'] = grupos.demanda_observable.transform(lambda x: x.shift().rolling(28,min_periods=1).count())
    for col in ['cantidad',*MIX]:
        panel[f'{col}_prev'] = grupos[col].transform(lambda x: x.shift().rolling(28,min_periods=1).sum())
    for col in MIX:
        panel[f'{col}_28d'] = (panel[f'{col}_prev']/panel.cantidad_prev.replace(0,np.nan)).fillna(0)
    panel['precio_esperado'] = panel.lista_vigente*(1-panel.descuento_28d)
    panel['precio_indice'] = panel.precio_esperado/panel.lista_referencia
    panel['log_lista_referencia'] = np.log(panel.lista_referencia.where(panel.lista_referencia > 0))
    panel['dia_semana'] = panel.fecha.dt.dayofweek
    panel['mes'] = panel.fecha.dt.month
    panel['dia_mes'] = panel.fecha.dt.day
    panel['tendencia_dias'] = (panel.fecha-pd.Timestamp('2025-01-01')).dt.days
    for col in CATEGORICAS:
        panel[col] = panel[col].fillna('sin_dato').astype(str)
    panel['entrenable'] = (~panel.censurado_stock & (panel.dias_observables_previos >= 14)
        & (panel.lista_vigente > 0) & (panel.precio_indice > 0)
        & panel[FEATURES].notna().all(axis=1))
    return panel


def precio_vigente(panel, sku, corte):
    """Precio neto actual del SKU: lista vigente con la mezcla de descuentos de los últimos 28 días."""
    historial = panel[(panel.sku == sku) & (panel.fecha <= pd.Timestamp(corte))]
    hoy = historial[historial.fecha == pd.Timestamp(corte)]
    if hoy.empty:
        raise DatosInsuficientes(f'{sku}: sin panel al corte')
    reciente = historial[historial.fecha > pd.Timestamp(corte)-pd.Timedelta(days=28)]
    bruto = float(reciente.bruto.sum())
    if bruto <= 0:
        raise DatosInsuficientes(f'{sku}: sin ventas en los últimos 28 días para fijar el precio efectivo')
    factor = float(reciente.valor_neto.sum())/bruto
    if not 0 < factor <= 1:
        raise DatosInsuficientes('Factor de descuento efectivo fuera de rango; revise precios transaccionales')
    fila = hoy.iloc[0]
    lista, referencia, costo = (float(fila.lista_vigente), float(fila.lista_referencia), float(fila.costo_vigente))
    if not all(np.isfinite(v) and v > 0 for v in (lista, referencia, costo)):
        raise DatosInsuficientes('Falta costo o precio de lista vigente')
    return {'lista': lista, 'lista_referencia': referencia, 'factor_neto': factor,
            'precio_neto': lista*factor, 'costo': costo}


def contexto_futuro(panel, sku, corte, horizonte, precio):
    """Contexto congelado en el origen: no usa ventas ni stock futuros. Devuelve FEATURES y fecha."""
    rows = []
    base = panel[(panel.sku == sku) & (panel.fecha <= pd.Timestamp(corte))]
    todas = base[base.fecha > pd.Timestamp(corte)-pd.Timedelta(days=28)]
    descuento = (1-todas.valor_neto.sum()/todas.bruto.sum()) if todas.bruto.sum() else None
    for bodega, historico in base.groupby('bodega_id'):
        reciente = historico[historico.fecha > pd.Timestamp(corte)-pd.Timedelta(days=28)]
        observables = reciente[~reciente.censurado_stock]
        if len(observables) < 14:
            raise DatosInsuficientes(f'{sku}/{bodega}: menos de 14 días con stock observable en 28 días')
        ultimo = historico.iloc[-1]
        if ultimo.fecha.date() != corte or not ultimo.stock_conocido:
            raise DatosInsuficientes(f'{sku}/{bodega}: falta inventario al corte')
        if not ultimo.lista_vigente > 0 or not ultimo.lista_referencia > 0:
            raise DatosInsuficientes('Precio de lista vigente no disponible')
        row = {c:ultimo[c] for c in CATEGORICAS}
        row['media_28d'] = float(observables.cantidad.mean())
        siete = observables[observables.fecha > pd.Timestamp(corte)-pd.Timedelta(days=7)]
        row['media_7d'] = float(siete.cantidad.mean()) if len(siete) else row['media_28d']
        row['descuento_28d'] = float(descuento) if descuento is not None else float(ultimo.descuento_28d)
        for col in MIX:
            row[f'{col}_28d'] = float(reciente[col].sum()/reciente.cantidad.sum()) if reciente.cantidad.sum() else 0
        row['log_lista_referencia'] = float(np.log(ultimo.lista_referencia))
        row['precio_indice'] = precio/float(ultimo.lista_referencia)
        for f in pd.date_range(pd.Timestamp(corte)+pd.Timedelta(days=1), periods=horizonte):
            rows.append({**row,'dia_semana':f.dayofweek,'mes':f.month,'dia_mes':f.day,
                         'tendencia_dias':(f-pd.Timestamp('2025-01-01')).days,'fecha':f})
    if not rows:
        raise DatosInsuficientes(f'SKU sin historial: {sku}')
    return pd.DataFrame(rows)[FEATURES+['fecha']]
