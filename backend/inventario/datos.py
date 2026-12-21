"""Datos al corte. No se usan estados finales ni atributos de proveedores como features."""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

CLAVES = ['sku', 'bodega_id']
BODEGAS_CIUDAD = {'Bogotá': 'BOD-BOG', 'Cali': 'BOD-BOG', 'Bucaramanga': 'BOD-BOG',
    'Medellín': 'BOD-MDE', 'Barranquilla': 'BOD-MDE', 'Pereira': 'BOD-MDE', 'Cartagena': 'BOD-MDE'}


def exigir(tabla, columnas, nombre):
    faltan = set(columnas) - set(tabla.columns)
    if faltan:
        raise ValueError(f'{nombre}: faltan columnas {sorted(faltan)}')


def fechas(tabla, columnas, opcionales=()):
    for c in columnas:
        tabla[c] = pd.to_datetime(tabla[c].replace('', None), errors='raise').dt.normalize()
        if c not in opcionales and tabla[c].isna().any():
            raise ValueError(f'Fecha obligatoria vacía: {c}')


def cantidades(tabla, columnas):
    for c in columnas:
        tabla[c] = pd.to_numeric(tabla[c], errors='raise')
        if not np.isfinite(tabla[c]).all() or (tabla[c] < 0).any():
            raise ValueError(f'{c}: se requieren cantidades finitas y no negativas')


@dataclass
class DatosInventario:
    diario: pd.DataFrame
    productos: pd.DataFrame
    ordenes: pd.DataFrame
    proveedores: pd.DataFrame
    fecha_catalogo: pd.Timestamp
    objetivo: str = 'pedidos'

    @property
    def fin(self):
        return self.diario.fecha.max()

    def pendientes(self, corte):
        """Recepción completa en fecha_recibida; el kit no tiene recepciones parciales."""
        corte = pd.Timestamp(corte)
        oc = self.ordenes.loc[self.ordenes.fecha_oc <= corte].copy()
        recibida = oc.fecha_recibida.notna() & (oc.fecha_recibida <= corte)
        oc = oc.loc[~recibida].copy()
        oc['cantidad_pendiente'] = oc.cantidad.astype(int)
        oc['retrasada'] = oc.fecha_esperada <= corte
        return oc.loc[oc.cantidad_pendiente > 0]


def desde_tablas(stock, pedidos, detalle, productos, ordenes, proveedores, *, objetivo='pedidos',
                 corte=None, fecha_catalogo=None, mapa_bodegas=None):
    if objetivo not in ('pedidos', 'salidas'):
        raise ValueError('Objetivo permitido: pedidos o salidas')
    stock, pedidos, detalle, productos, ordenes, proveedores = (
        t.copy() for t in (stock, pedidos, detalle, productos, ordenes, proveedores))
    exigir(stock, ['fecha', *CLAVES, 'existencia_final', 'entradas', 'salidas'], 'inventario_diario')
    exigir(pedidos, ['pedido_id', 'fecha'], 'pedidos')
    exigir(detalle, ['pedido_id', 'sku', 'cantidad', 'valor_neto'], 'pedidos_detalle')
    exigir(productos, ['sku', 'clase_abc', 'proveedor_id'], 'productos')
    exigir(ordenes, ['oc_id', *CLAVES, 'proveedor_id', 'fecha_oc', 'fecha_esperada',
                     'fecha_recibida', 'cantidad'], 'ordenes_compra')
    exigir(proveedores, ['proveedor_id'], 'proveedores')
    fechas(stock, ['fecha']); fechas(pedidos, ['fecha'])
    fechas(ordenes, ['fecha_oc', 'fecha_esperada', 'fecha_recibida'], ['fecha_recibida'])
    catalogo_al = pd.Timestamp(fecha_catalogo) if fecha_catalogo else stock.fecha.max()
    if corte is not None:
        corte = pd.Timestamp(corte)
        stock = stock.loc[stock.fecha <= corte].copy()
        pedidos = pedidos.loc[pedidos.fecha <= corte].copy()
        ordenes = ordenes.loc[ordenes.fecha_oc <= corte].copy()
    if stock.empty:
        raise ValueError('No hay inventario al corte solicitado')
    if stock.duplicated(['fecha', *CLAVES]).any():
        raise ValueError('Inventario duplicado por fecha, SKU y bodega')
    for tabla, clave, nombre in ((productos, ['sku'], 'productos'), (pedidos, ['pedido_id'], 'pedidos'),
                                (proveedores, ['proveedor_id'], 'proveedores'),
                                (ordenes, ['oc_id', *CLAVES], 'ordenes_compra')):
        if tabla.duplicated(clave).any():
            raise ValueError(f'Claves duplicadas en {nombre}')
    if not productos.clase_abc.isin(['A', 'B', 'C']).all():
        raise ValueError('Clase ABC desconocida')
    cantidades(stock, ['existencia_final', 'entradas', 'salidas'])
    cantidades(detalle, ['cantidad', 'valor_neto']); cantidades(ordenes, ['cantidad'])
    if (ordenes.cantidad % 1 != 0).any():
        raise ValueError('Las órdenes deben expresarse en unidades enteras')
    if ((ordenes.fecha_esperada < ordenes.fecha_oc) |
        (ordenes.fecha_recibida.notna() & (ordenes.fecha_recibida < ordenes.fecha_oc))).any():
        raise ValueError('Fechas de orden de compra inconsistentes')
    if not set(stock.sku) <= set(productos.sku) or not set(ordenes.sku) <= set(productos.sku):
        raise ValueError('SKU de inventario/órdenes ausente del catálogo')
    if not set(ordenes.proveedor_id) <= set(proveedores.proveedor_id):
        raise ValueError('Proveedor de orden ausente del catálogo')
    if 'bodega_id' not in pedidos:
        exigir(pedidos, ['ciudad'], 'pedidos sin bodega_id')
        pedidos['bodega_id'] = pedidos.ciudad.map(mapa_bodegas or BODEGAS_CIUDAD)
    if pedidos.bodega_id.isna().any():
        raise ValueError('Pedido sin bodega: configure la asignación ciudad→bodega')
    lineas = detalle.merge(pedidos[['pedido_id', 'fecha', 'bodega_id']], on='pedido_id',
                           how='inner', validate='many_to_one')
    demanda = lineas.groupby(['fecha', *CLAVES], as_index=False).agg(
        pedidos_unidades=('cantidad', 'sum'), ventas_cop=('valor_neto', 'sum'))
    inventario_claves = pd.MultiIndex.from_frame(stock[['fecha', *CLAVES]])
    demanda_claves = pd.MultiIndex.from_frame(demanda[['fecha', *CLAVES]])
    if not demanda_claves.isin(inventario_claves).all():
        raise ValueError('Hay demanda sin inventario diario correspondiente; no se imputan bodegas ni días')
    diario = stock.merge(demanda, on=['fecha', *CLAVES], how='left', validate='one_to_one')
    diario[['pedidos_unidades', 'ventas_cop']] = diario[['pedidos_unidades', 'ventas_cop']].fillna(0)
    diario = diario.sort_values([*CLAVES, 'fecha']).reset_index(drop=True)
    grupos = diario.groupby(CLAVES).fecha
    resumen = grupos.agg(['min', 'max', 'count'])
    if (resumen['count'] != (resumen['max'] - resumen['min']).dt.days + 1).any():
        raise ValueError('Faltan días de inventario: ausencia de registro no equivale a demanda cero')
    if (resumen['max'] != diario.fecha.max()).any():
        raise ValueError('Las series de inventario no terminan en el mismo corte')
    diario['demanda'] = diario.pedidos_unidades if objetivo == 'pedidos' else diario.salidas
    return DatosInventario(diario, productos, ordenes, proveedores, catalogo_al, objetivo)


def cargar_csv(kit, **opciones):
    raiz = Path(kit)
    if (raiz / 'datos' / 'csv').is_dir():
        raiz = raiz / 'datos' / 'csv'
    elif (raiz / 'csv').is_dir():
        raiz = raiz / 'csv'
    nombres = ['inventario_diario', 'pedidos', 'pedidos_detalle', 'productos', 'ordenes_compra', 'proveedores']
    tablas = []
    for n in nombres:
        ruta = raiz / f'{n}.csv'
        if not ruta.is_file():
            raise ValueError(f'No se encuentra {ruta}')
        tablas.append(pd.read_csv(ruta, encoding='utf-8-sig', keep_default_na=False))
    return desde_tablas(*tablas, **opciones)
