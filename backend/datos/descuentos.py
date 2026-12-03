"""Control semanal de descuentos (COM-POL-002): pasa o no pasa por vendedor, sin modelo.

El resultado lo dicta la política vigente, línea por línea. El beneficio comercial se calcula
aparte, como contexto para el gerente, y nunca cambia el resultado ni las medidas exigidas.
"""
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from conocimiento.catalogo import PoliticaInvalida, politicas_para
from datos.clientes import evidencia

VERSION = 'control-descuentos-1'
REGIONES = {'Barranquilla': 'Caribe', 'Cartagena': 'Caribe', 'Bogotá': 'Centro', 'Bucaramanga': 'Oriente',
            'Cali': 'Occidente', 'Medellín': 'Antioquia y Eje Cafetero', 'Pereira': 'Antioquia y Eje Cafetero'}
# valor_neto viene redondeado a pesos: diferencias menores no son un descuento adicional.
TOLERANCIA_PP = 0.05
SEMANAS_HISTORIAL = 12


@dataclass(frozen=True)
class Reglas:
    topes: dict[str, tuple[float, float]]  # segmento: (sin aprobación, con aprobación especial)
    marca: str
    semanas_consecutivas: int
    vigente_desde: date
    ids: tuple[str, ...]


def reglas(corte: date) -> Reglas | None:
    """Reglas de COM-POL-002 vigentes al corte, leídas del catálogo; None antes de su vigencia."""
    fragmentos = [f for f in politicas_para('descuentos', corte) if f.codigo == 'COM-POL-002']
    if not fragmentos:
        return None
    topes = {f.metadata['segmento']: (float(f.metadata['tope_sin_aprobacion_pct']),
                                      float(f.metadata['tope_con_aprobacion_pct']))
             for f in fragmentos if 'segmento' in f.metadata}
    marcas = [f.metadata['marca_aprobacion'] for f in fragmentos if 'marca_aprobacion' in f.metadata]
    semanas = [f.metadata['semanas_consecutivas'] for f in fragmentos if 'semanas_consecutivas' in f.metadata]
    if not topes or len(marcas) != 1 or len(semanas) != 1:
        raise PoliticaInvalida(f'COM-POL-002 incompleta al {corte}: faltan topes, marca o regla de semanas')
    return Reglas(topes, str(marcas[0]).strip().upper(), int(semanas[0]),
                  min(f.vigente_desde for f in fragmentos), tuple(sorted(f.id for f in fragmentos)))


def semana_cerrada(corte: date) -> tuple[date, date]:
    """Última semana lunes-domingo terminada al corte (el domingo del corte cuenta como cerrado)."""
    fin = corte-timedelta(days=(corte.weekday()+1) % 7)
    return fin-timedelta(days=6), fin


def _lineas(snapshot) -> pd.DataFrame:
    """Líneas no canceladas al corte con lista vigente, segmento, región y descuento efectivo."""
    if 'descuentos:lineas' in snapshot.cache:
        return snapshot.cache['descuentos:lineas']
    ciudad = {p['pedido_id']: p['ciudad'] for p in snapshot.pedidos}
    columnas = ['pedido_id', 'fecha', 'cliente_id', 'vendedor_id', 'sku', 'linea', 'cantidad', 'precio_unitario',
                'descuento_pct', 'aprobacion_especial', 'valor_neto', 'costo_unitario']
    df = pd.DataFrame([{k: r.get(k) for k in columnas} for r in snapshot.lineas if r['estado'] != 'Cancelado'],
                      columns=columnas)
    df['fecha'] = pd.to_datetime(df.fecha.astype(str).str[:10])
    for col in ('cantidad', 'precio_unitario', 'descuento_pct', 'valor_neto', 'costo_unitario'):
        df[col] = pd.to_numeric(df[col])
    df['region'] = df.pedido_id.map(ciudad).map(REGIONES)
    df['segmento'] = df.cliente_id.map({c: r['segmento'] for c, r in snapshot.clientes.items()})
    precios = pd.DataFrame(snapshot.precios, columns=['sku', 'fecha_vigencia', 'precio_lista'])
    precios['fecha_vigencia'] = pd.to_datetime(precios.fecha_vigencia.astype(str).str[:10])
    precios['precio_lista'] = pd.to_numeric(precios.precio_lista)
    df = pd.merge_asof(df.sort_values('fecha'), precios.sort_values('fecha_vigencia'), left_on='fecha',
                       right_on='fecha_vigencia', by='sku', direction='backward') \
        .drop(columns='fecha_vigencia').rename(columns={'precio_lista': 'lista_vigente'})
    df['bruto_lista'] = df.cantidad*df.lista_vigente
    # El descuento efectivo incluye el que se da bajando el precio unitario sin registrarlo.
    df['descuento_efectivo_pct'] = 100*(1-df.valor_neto/df.bruto_lista)
    df['precio_fuera_lista'] = (df.precio_unitario-df.lista_vigente).abs() > .5
    df['margen_cop'] = df.valor_neto-df.cantidad*df.costo_unitario
    df['bajo_costo'] = df.margen_cop < 0
    snapshot.cache['descuentos:lineas'] = df.reset_index(drop=True)
    return snapshot.cache['descuentos:lineas']


def _evaluar(t: pd.DataFrame, r: Reglas) -> pd.DataFrame:
    t = t.copy()
    t['tope_sin'] = t.segmento.map({s: v[0] for s, v in r.topes.items()})
    t['tope_con'] = t.segmento.map({s: v[1] for s, v in r.topes.items()})
    if t.tope_sin.isna().any():
        raise PoliticaInvalida('Hay líneas de segmentos sin tope en COM-POL-002')
    t['aprobada'] = t.aprobacion_especial.astype(str).str.strip().str.upper() == r.marca
    d = t.descuento_efectivo_pct
    exceso_sin = d - t.tope_sin
    exceso_especial = d - t.tope_con
    # La frontera incluye la tolerancia. Descarta el ruido del cálculo binario antes de comparar.
    t['sobre_tope_sin_aprobacion'] = exceso_sin.round(12).gt(TOLERANCIA_PP) & ~t.aprobada
    t['sobre_tope_especial'] = exceso_especial.round(12).gt(TOLERANCIA_PP)
    # El control es de descuentos. Una venta bajo costo con descuento dentro del tope viene del precio
    # de lista o del costo, no de la práctica del vendedor: se informa aparte y no reprueba la semana.
    t['fuera_politica'] = t.sobre_tope_sin_aprobacion | t.sobre_tope_especial
    exceso = exceso_especial.where(t.aprobada, exceso_sin)
    t['exceso_cop'] = (t.bruto_lista*exceso.clip(lower=0)/100).where(t.fuera_politica, 0)
    t['perdida_bajo_costo_cop'] = (-t.margen_cop).where(t.bajo_costo & t.fuera_politica, 0)
    # Sin margen negativo y dentro del tope especial: la política permitía pedir aprobación.
    t['aprobable'] = t.fuera_politica & ~t.bajo_costo & ~t.sobre_tope_especial
    return t


def _semana(t: pd.DataFrame, inicio: date, fin: date, desde: date) -> pd.DataFrame:
    return t[(t.fecha >= pd.Timestamp(max(inicio, desde))) & (t.fecha <= pd.Timestamp(fin))]


def _fila_control(t: pd.DataFrame) -> dict:
    f = t[t.fuera_politica]
    return {'lineas': len(t), 'lineas_fuera_politica': len(f),
            'lineas_sobre_tope_sin_aprobacion': int(t.sobre_tope_sin_aprobacion.sum()),
            'lineas_sobre_tope_especial': int(t.sobre_tope_especial.sum()),
            'lineas_bajo_costo': int((t.bajo_costo & t.fuera_politica).sum()),
            'lineas_bajo_costo_dentro_tope': int((t.bajo_costo & ~t.fuera_politica).sum()),
            'lineas_precio_fuera_lista': int((t.precio_fuera_lista & t.fuera_politica).sum()),
            'lineas_aprobables': int(t.aprobable.sum()),
            'descuento_max_pct': round(float(f.descuento_efectivo_pct.max()), 1) if len(f) else None,
            'exceso_descuento_cop': round(float(t.exceso_cop.sum())),
            'perdida_bajo_costo_cop': round(float(t.perdida_bajo_costo_cop.sum())),
            'ventas_netas_cop': round(float(t.valor_neto.sum())),
            'resultado': 'NO PASA' if len(f) else 'PASA'}


def _semanas_seguidas(t: pd.DataFrame, vendedor: str, fin: date, r: Reglas) -> int:
    seguidas, actual = 0, fin
    while actual-timedelta(days=6) >= r.vigente_desde-timedelta(days=6):
        semana = _semana(t[t.vendedor_id == vendedor], actual-timedelta(days=6), actual, r.vigente_desde)
        if not semana.fuera_politica.any():
            break
        seguidas += 1
        actual -= timedelta(days=7)
    return seguidas


def control_semanal(snapshot, fin: date | None = None) -> dict | None:
    """Pasa/no pasa de cada vendedor en la semana cerrada al corte (o la que termina en `fin`)."""
    inicio, fin = semana_cerrada(fin or snapshot.corte)
    if fin > snapshot.corte:
        raise ValueError('La semana debe estar cerrada al corte')
    r = reglas(fin)
    if r is None:
        return None
    t = _evaluar(_lineas(snapshot)[lambda x: x.fecha <= pd.Timestamp(fin)], r)
    semana = _semana(t, inicio, fin, r.vigente_desde)
    vendedores = []
    for vendedor in sorted(t.vendedor_id.dropna().unique()):
        propias = semana[semana.vendedor_id == vendedor]
        region = t.loc[t.vendedor_id == vendedor, 'region'].mode()
        fila = {'vendedor_id': vendedor, 'region': region.iloc[0] if len(region) else None, **_fila_control(propias)}
        seguidas = _semanas_seguidas(t, vendedor, fin, r) if fila['resultado'] == 'NO PASA' else 0
        vendedores.append({**fila, 'semanas_consecutivas_no_pasa': seguidas,
                           'pierde_facultad_cotizar': seguidas >= r.semanas_consecutivas})
    return {'semana_inicio': inicio, 'semana_fin': fin, 'politica': list(r.ids),
            'umbral_semanas_consecutivas': r.semanas_consecutivas, 'vendedores': vendedores}


def _resumen(t: pd.DataFrame) -> dict:
    ventas = float(t.valor_neto.sum()); margen = float(t.margen_cop.sum())
    return {'ventas_netas_cop': round(ventas), 'margen_bruto_cop': round(margen),
            'margen_pct': round(100*margen/ventas, 1) if ventas else None,
            'clientes': int(t.cliente_id.nunique()), 'pedidos': int(t.pedido_id.nunique())}


def _variacion(actual, base):
    return round(100*(actual/base-1), 1) if base else None


def evidencia_vendedor(snapshot, vendedor_id: str, fin: date) -> list:
    """Consultas registradas para el expediente: resultado, historial, beneficio, clientes y patrón común."""
    control = control_semanal(snapshot, fin)
    if control is None:
        raise ValueError('COM-POL-002 no estaba vigente en esa semana')
    inicio, fin = control['semana_inicio'], control['semana_fin']
    r = reglas(fin)
    t = _evaluar(_lineas(snapshot)[lambda x: x.fecha <= pd.Timestamp(fin)], r)
    fila = next((v for v in control['vendedores'] if v['vendedor_id'] == vendedor_id), None)
    if fila is None:
        raise ValueError(f'{vendedor_id} no tiene ventas registradas al corte')
    parametros = {'vendedor_id': vendedor_id, 'semana_inicio': str(inicio), 'semana_fin': str(fin),
                  'data_version': snapshot.version, 'formula_version': VERSION}
    region = fila['region']
    consultas = [evidencia('control_descuentos_semana', snapshot.corte, [{
        'vendedor_id': vendedor_id, 'region': region, 'semana_inicio': inicio, 'semana_fin': fin,
        **{k: v for k, v in fila.items() if k not in ('vendedor_id', 'region')},
        'umbral_semanas_consecutivas': r.semanas_consecutivas}], parametros)]

    historial = []
    for k in range(SEMANAS_HISTORIAL):
        hasta = fin-timedelta(days=7*k)
        if hasta < r.vigente_desde:
            break
        semana = _semana(t[t.vendedor_id == vendedor_id], hasta-timedelta(days=6), hasta, r.vigente_desde)
        historial.append({'semana_inicio': hasta-timedelta(days=6), 'semana_fin': hasta,
                          'lineas': len(semana), 'lineas_fuera_politica': int(semana.fuera_politica.sum()),
                          'exceso_descuento_cop': round(float(semana.exceso_cop.sum())),
                          'resultado': 'NO PASA' if semana.fuera_politica.any() else 'PASA'})
    consultas.append(evidencia('historial_control_descuentos', snapshot.corte, historial, parametros))

    # Beneficio: la racha actual (mínimo 4 y máximo 13 semanas) frente al mismo número de semanas previas.
    semanas = min(13, max(4, fila['semanas_consecutivas_no_pasa']))
    desde = fin-timedelta(days=7*semanas-1); base_desde = desde-timedelta(days=7*semanas)
    periodo = t[(t.fecha >= pd.Timestamp(desde)) & (t.fecha <= pd.Timestamp(fin))]
    base = t[(t.fecha >= pd.Timestamp(base_desde)) & (t.fecha < pd.Timestamp(desde))]
    propio_p, propio_b = periodo[periodo.vendedor_id == vendedor_id], base[base.vendedor_id == vendedor_id]
    pares_p = periodo[(periodo.region == region) & (periodo.vendedor_id != vendedor_id)]
    pares_b = base[(base.region == region) & (base.vendedor_id != vendedor_id)]
    vp, vb, pp, pb = map(_resumen, (propio_p, propio_b, pares_p, pares_b))
    var_ventas_pares = _variacion(pp['ventas_netas_cop'], pb['ventas_netas_cop'])
    var_margen_pares = _variacion(pp['margen_bruto_cop'], pb['margen_bruto_cop'])
    region_p = periodo[periodo.region == region].valor_neto.sum(); region_b = base[base.region == region].valor_neto.sum()
    fuera = propio_p[propio_p.fuera_politica]; dentro = propio_p[~propio_p.fuera_politica]
    primeras = t[t.vendedor_id == vendedor_id].groupby('cliente_id').fecha.min()
    nuevos = set(primeras[primeras >= pd.Timestamp(desde)].index)
    nuevos_fuera = set(fuera.cliente_id) & nuevos
    beneficio = {
        'semanas_comparadas': semanas, 'periodo_inicio': desde, 'periodo_fin': fin,
        'base_inicio': base_desde, 'base_fin': desde-timedelta(days=1),
        'base_completa': bool(pd.Timestamp(base_desde) >= t.fecha.min()),
        **{f'{k}_periodo': v for k, v in vp.items()}, **{f'{k}_base': v for k, v in vb.items()},
        'variacion_ventas_pct': _variacion(vp['ventas_netas_cop'], vb['ventas_netas_cop']),
        'variacion_margen_pct': _variacion(vp['margen_bruto_cop'], vb['margen_bruto_cop']),
        'variacion_ventas_pares_region_pct': var_ventas_pares,
        'variacion_margen_pares_region_pct': var_margen_pares,
        'vendedores_pares_region': int(pares_p.vendedor_id.nunique()),
        'diferencia_ventas_vs_pares_pp': round(_variacion(vp['ventas_netas_cop'], vb['ventas_netas_cop'])-var_ventas_pares, 1)
            if vb['ventas_netas_cop'] and var_ventas_pares is not None else None,
        'diferencia_margen_vs_pares_pp': round(_variacion(vp['margen_bruto_cop'], vb['margen_bruto_cop'])-var_margen_pares, 1)
            if vb['margen_bruto_cop'] and var_margen_pares is not None else None,
        'ventas_incrementales_vs_pares_cop': round(vp['ventas_netas_cop']-vb['ventas_netas_cop']*(1+var_ventas_pares/100))
            if var_ventas_pares is not None else None,
        'margen_incremental_vs_pares_cop': round(vp['margen_bruto_cop']-vb['margen_bruto_cop']*(1+var_margen_pares/100))
            if var_margen_pares is not None else None,
        'participacion_region_periodo_pct': float(round(100*vp['ventas_netas_cop']/region_p, 1)) if region_p else None,
        'participacion_region_base_pct': float(round(100*vb['ventas_netas_cop']/region_b, 1)) if region_b else None,
        'participacion_empresa_periodo_pct': float(round(100*vp['ventas_netas_cop']/periodo.valor_neto.sum(), 1)) if len(periodo) else None,
        'lineas_fuera_politica_periodo': len(fuera),
        'ventas_fuera_politica_cop': round(float(fuera.valor_neto.sum())),
        'ventas_fuera_politica_pct': float(round(100*fuera.valor_neto.sum()/vp['ventas_netas_cop'], 1)) if vp['ventas_netas_cop'] else None,
        'margen_lineas_fuera_politica_pct': _resumen(fuera)['margen_pct'],
        'margen_lineas_en_politica_pct': _resumen(dentro)['margen_pct'],
        'exceso_descuento_periodo_cop': round(float(fuera.exceso_cop.sum())),
        'perdida_bajo_costo_periodo_cop': round(float(fuera.perdida_bajo_costo_cop.sum())),
        'clientes_nuevos_periodo': len(nuevos),
        'clientes_nuevos_con_descuento_fuera_politica': len(nuevos_fuera),
        'ventas_clientes_nuevos_fuera_politica_cop': round(float(propio_p[propio_p.cliente_id.isin(nuevos_fuera)].valor_neto.sum())),
        'lectura': 'Comparación descriptiva con los demás vendedores de la región; no prueba que el descuento causara las ventas.'}
    consultas.append(evidencia('beneficio_vendedor', snapshot.corte, [beneficio], parametros))

    clientes = []
    for cliente, g in fuera.groupby('cliente_id'):
        previas = propio_b[propio_b.cliente_id == cliente].valor_neto.sum()
        clientes.append({'cliente_id': cliente, 'segmento': g.segmento.iloc[0],
                         'tope_sin_aprobacion_pct': float(g.tope_sin.iloc[0]),
                         'lineas_fuera_politica': len(g),
                         'descuento_max_pct': round(float(g.descuento_efectivo_pct.max()), 1),
                         'ventas_fuera_politica_cop': round(float(g.valor_neto.sum())),
                         'margen_fuera_politica_pct': _resumen(g)['margen_pct'],
                         'exceso_descuento_cop': round(float(g.exceso_cop.sum())),
                         'compras_base_cop': round(float(previas)),
                         'cliente_nuevo': cliente in nuevos})
    clientes.sort(key=lambda c: -c['exceso_descuento_cop'])
    consultas.append(evidencia('clientes_fuera_politica', snapshot.corte, clientes[:10], parametros))

    # Mismo precio fuera de lista en varios vendedores: posible precio mal cargado, no exime el control.
    fuera_lista = periodo[periodo.precio_fuera_lista & periodo.fuera_politica]
    patron = []
    for (sku, precio), g in fuera_lista.groupby(['sku', 'precio_unitario']):
        if g.vendedor_id.nunique() >= 2 and vendedor_id in set(g.vendedor_id):
            patron.append({'sku': sku, 'precio_unitario': float(precio), 'lista_vigente': float(g.lista_vigente.iloc[0]),
                           'descuento_efectivo_pct': round(float(g.descuento_efectivo_pct.iloc[0]), 1),
                           'vendedores': ', '.join(sorted(g.vendedor_id.unique())),
                           'numero_vendedores': int(g.vendedor_id.nunique()),
                           'regiones': ', '.join(sorted(g.region.dropna().unique())),
                           'lineas': len(g), 'desde': g.fecha.min().date(), 'hasta': g.fecha.max().date()})
    consultas.append(evidencia('patron_comun_precio', snapshot.corte, patron, parametros))
    return consultas
