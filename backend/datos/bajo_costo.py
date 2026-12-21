"""Ventas bajo el costo del proveedor (COM-POL-002: prohibido sin aprobación escrita de Gerencia General).

Cada línea vendida con valor neto menor que su costo es una pérdida ya facturada. La causa se clasifica con la
política, para no culpar al vendedor de lo que no hizo: precio por debajo de la lista, descuento sobre el tope
del segmento, o una lista que ya no cubre el costo (venta correcta, precio desactualizado). Los hechos del
informe (quién, cuánto, si es mucho frente a lo que ese vendedor aporta) se calculan aquí, nunca en el modelo.
"""
from datetime import date, timedelta

import pandas as pd

from datos.clientes import evidencia
from datos.descuentos import TOLERANCIA_PP, _lineas
from datos.descuentos import reglas as reglas_descuentos

VERSION = 'ventas-bajo-costo-2'
DIAS_APORTE = 30
DIAS_CIERRE = 7
GRAVEDAD = ((5.0, 'alta'), (1.0, 'media'))
CAUSAS = {
    'precio_fuera_de_lista': 'facturó por debajo del precio de lista sin descuento que lo explique',
    'descuento_sobre_tope': 'dio un descuento mayor al tope de su segmento',
    'lista_no_cubre_costo': 'vendió a precio de lista y con descuento permitido: la lista ya no cubre el costo',
    'por_verificar': 'registró una venta con pérdida; falta información para determinar la causa',
}
ATRIBUIBLES = ('precio_fuera_de_lista', 'descuento_sobre_tope')


def episodio(vendedor: str, desde: date) -> str:
    return f'bajo_costo:{vendedor}:{desde}'


def _clasificadas(snapshot) -> pd.DataFrame:
    """Líneas facturadas al corte; ni cancelaciones ni pedidos pendientes son pérdidas realizadas."""
    clave = 'bajo_costo:lineas'
    if clave in snapshot.cache:
        return snapshot.cache[clave]
    t = _lineas(snapshot).copy()
    facturados = {p['pedido_id'] for p in snapshot.pedidos if p['estado'] == 'Facturado'}
    t = t.loc[t.pedido_id.isin(facturados) & (t.cantidad > 0)].copy()
    r = reglas_descuentos(snapshot.corte)
    t['tope_pct'] = float('nan')
    if r is not None:
        marca = t.aprobacion_especial.astype(str).str.strip().str.upper() == r.marca
        t['tope_pct'] = t.segmento.map({k: v[0] for k, v in r.topes.items()}) \
            .where(~marca, t.segmento.map({k: v[1] for k, v in r.topes.items()}))
    t['perdida_cop'] = (-t.margen_cop).clip(lower=0)
    t['causa'] = None
    bajo = t.margen_cop < 0
    fuera_lista = t.precio_unitario < t.lista_vigente-0.5
    sobre_tope = t.descuento_pct > t.tope_pct+TOLERANCIA_PP
    concuerda = (t.valor_neto-t.cantidad*t.precio_unitario*(1-t.descuento_pct/100)).abs() <= 0.5
    lista_insuficiente = ((t.precio_unitario-t.lista_vigente).abs() <= 0.5) & t.tope_pct.notna() & ~sobre_tope & concuerda
    t.loc[bajo, 'causa'] = 'por_verificar'
    t.loc[bajo & lista_insuficiente, 'causa'] = 'lista_no_cubre_costo'
    t.loc[bajo & sobre_tope, 'causa'] = 'descuento_sobre_tope'
    t.loc[bajo & fuera_lista, 'causa'] = 'precio_fuera_de_lista'
    snapshot.cache[clave] = t
    return t


def ventas_del_dia(snapshot, dia: date | None = None) -> pd.DataFrame:
    t = _clasificadas(snapshot)
    dia = dia or snapshot.corte
    return t.loc[t.causa.notna() & (t.fecha == pd.Timestamp(dia))]


def ultima_venta_bajo_costo(snapshot, vendedor: str) -> date | None:
    t = _clasificadas(snapshot)
    propias = t.loc[t.causa.notna() & (t.vendedor_id == vendedor)]
    return propias.fecha.max().date() if len(propias) else None


def _aporte(t: pd.DataFrame, desde: date, hasta: date) -> pd.DataFrame:
    """Ventas y margen bruto por vendedor en la ventana, incluidas las líneas con pérdida."""
    v = t.loc[(t.fecha >= pd.Timestamp(desde)) & (t.fecha <= pd.Timestamp(hasta))]
    g = v.groupby('vendedor_id').agg(ventas_cop=('valor_neto', 'sum'), margen_cop=('margen_cop', 'sum'),
                                     region=('region', lambda x: x.mode().iloc[0] if x.notna().any() else None))
    g['margen_pct'] = (100*g.margen_cop/g.ventas_cop.where(g.ventas_cop != 0)).round(1)
    g['posicion'] = g.margen_cop.rank(ascending=False, method='min').astype(int)
    return g


def gravedad(porcentaje: float | None) -> str:
    if porcentaje is None:
        return 'alta'
    return next((nombre for umbral, nombre in GRAVEDAD if porcentaje >= umbral), 'baja')


def hechos(snapshot, vendedor: str, desde: date) -> list:
    """Consultas registradas del episodio del vendedor: líneas del día, resumen y aporte frente a sus pares."""
    corte = snapshot.corte
    t = _clasificadas(snapshot)
    hoy = ventas_del_dia(snapshot)
    propias_hoy = hoy.loc[hoy.vendedor_id == vendedor]
    if propias_hoy.empty:
        raise ValueError(f'{vendedor} no vendió bajo costo el {corte}')
    episodio_ = t.loc[t.causa.notna() & (t.vendedor_id == vendedor) & (t.fecha >= pd.Timestamp(desde))]
    aporte = _aporte(t, corte-timedelta(days=DIAS_APORTE-1), corte)
    propio = aporte.loc[vendedor] if vendedor in aporte.index else None
    margen_30 = float(propio.margen_cop) if propio is not None else 0.0
    pct_dia = round(100*float(propias_hoy.perdida_cop.sum())/margen_30, 2) if margen_30 > 0 else None
    pct_episodio = round(100*float(episodio_.perdida_cop.sum())/margen_30, 2) if margen_30 > 0 else None
    causas = propias_hoy.groupby('causa').perdida_cop.sum().sort_values(ascending=False)
    otros = set()
    fuera = hoy.loc[hoy.causa == 'precio_fuera_de_lista']
    for (sku, precio), g in fuera.groupby(['sku', fuera.precio_unitario.round()]):
        if vendedor in set(g.vendedor_id):
            otros |= set(g.vendedor_id) - {vendedor}
    region = propias_hoy.region.mode().iloc[0] if propias_hoy.region.notna().any() else None
    resumen = {
        'vendedor_id': vendedor, 'region': region, 'fecha': corte,
        'lineas_dia': len(propias_hoy), 'perdida_dia_cop': round(float(propias_hoy.perdida_cop.sum())),
        'ventas_bajo_costo_dia_cop': round(float(propias_hoy.valor_neto.sum())),
        'causa_principal': causas.index[0],
        'lineas_atribuibles_al_vendedor': int(propias_hoy.causa.isin(ATRIBUIBLES).sum()),
        'otros_vendedores_mismo_precio': ', '.join(sorted(otros)),
        'episodio_desde': desde, 'lineas_episodio': len(episodio_), 'dias_con_perdida': int(episodio_.fecha.nunique()),
        'perdida_episodio_cop': round(float(episodio_.perdida_cop.sum())),
        'ventas_30d_cop': round(float(propio.ventas_cop)) if propio is not None else 0,
        'margen_30d_cop': round(margen_30),
        'margen_30d_pct': float(propio.margen_pct) if propio is not None and pd.notna(propio.margen_pct) else None,
        'aporte_desde': corte-timedelta(days=DIAS_APORTE-1), 'aporte_hasta': corte,
        'dias_aporte': DIAS_APORTE, 'politica_vigente': reglas_descuentos(corte) is not None,
        'posicion_margen_30d': int(propio.posicion) if propio is not None else None, 'vendedores_activos': len(aporte),
        'margen_promedio_vendedor_30d_cop': round(float(aporte.margen_cop.mean())) if len(aporte) else 0,
        'perdida_dia_pct_margen_30d': pct_dia, 'perdida_episodio_pct_margen_30d': pct_episodio,
        'gravedad': gravedad(pct_episodio)}
    lineas = [{'pedido_id': x.pedido_id, 'cliente_id': x.cliente_id, 'segmento': x.segmento, 'sku': x.sku, 'linea': x.linea,
               'cantidad': float(x.cantidad), 'precio_unitario_cop': float(x.precio_unitario),
               'lista_vigente_cop': float(x.lista_vigente) if pd.notna(x.lista_vigente) else None,
               'descuento_pct': float(x.descuento_pct),
               'tope_descuento_pct': float(x.tope_pct) if pd.notna(x.tope_pct) else None,
               'costo_unitario_cop': float(x.costo_unitario), 'valor_neto_cop': float(x.valor_neto),
               'perdida_cop': round(float(x.perdida_cop)), 'causa': x.causa}
              for x in propias_hoy.sort_values('perdida_cop', ascending=False).itertuples()]
    pares = aporte.loc[aporte.region == region] if region else aporte
    filas_pares = [{'vendedor_id': v, 'ventas_30d_cop': round(float(f.ventas_cop)), 'margen_30d_cop': round(float(f.margen_cop)),
                    'margen_30d_pct': float(f.margen_pct) if pd.notna(f.margen_pct) else None,
                    'posicion_margen_30d': int(f.posicion)}
                   for v, f in pares.sort_values('margen_cop', ascending=False).iterrows()]
    parametros = {'vendedor_id': vendedor, 'episodio_desde': str(desde), 'data_version': snapshot.version,
                  'formula_version': VERSION}
    return [evidencia('resumen_bajo_costo_vendedor', corte, [resumen], parametros),
            evidencia('ventas_bajo_costo_dia', corte, lineas, parametros),
            evidencia('aporte_vendedores_region_30d', corte, filas_pares, parametros)]


def partes(episodio_: str) -> tuple[str, date]:
    _, vendedor, desde = episodio_.split(':')
    return vendedor, date.fromisoformat(desde)
