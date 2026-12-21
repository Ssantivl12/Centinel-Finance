"""Control de margen sin modelo: reglas de OPE-POL-007 y COM-POL-002, KPI de metricas.yaml y puente contable.

Las causas se detectan con la política: alza de costo sin revisión de precio (salto entre vigencias o deriva
acumulada desde la última lista) y venta a un precio distinto de la lista. La caída del margen de una línea es
un síntoma: el puente contable reparte la variación entre costo, lista, precio fuera de lista, descuento y mezcla,
y la atribuye a una causa ya detectada o la deja sin causa única. Los precios propuestos se calculan aquí; el
modelo de lenguaje solo los explica.
"""
import math
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from conocimiento.catalogo import PoliticaInvalida, politicas_para
from datos.calendario import dias_habiles_entre, sumar_dias_habiles
from datos.clientes import evidencia
from datos.descuentos import _lineas
from datos.descuentos import reglas as reglas_descuentos

VERSION = 'control-margen-1'
CAIDA_PP = 3.0
VENTANA_DIAS = 7
VENTANAS_BASE = 8
VENTANAS_SERIE = 13
DIAS_RITMO = 28
DIAS_PATRON = 56
ELASTICIDADES = (1.0, 2.0)
TOLERANCIA_PRECIO = 0.5
COMPONENTES = ('mezcla', 'costo', 'lista', 'fuera_lista', 'descuento', 'descuento_fuera_politica')
DESCUENTOS = 'descuentos:fuera_politica'


@dataclass(frozen=True)
class Reglas:
    umbral_alza_pct: float
    plazo_dias_habiles: int
    minimos: dict[str, float]
    ids: tuple[str, ...]
    vigente_desde: date


def reglas(corte: date) -> Reglas | None:
    """Revisión de precios y márgenes mínimos de OPE-POL-007 vigentes al corte; None antes de su vigencia."""
    fragmentos = [f for f in politicas_para('pricing', corte) if f.codigo == 'OPE-POL-007']
    if not fragmentos:
        return None
    revision = [f for f in fragmentos if 'aumento_costo_pct_mayor_a' in f.metadata]
    minimos = {f.metadata['linea']: float(f.metadata['margen_minimo_pct'])
               for f in fragmentos if 'margen_minimo_pct' in f.metadata}
    if len(revision) != 1 or not minimos:
        raise PoliticaInvalida(f'OPE-POL-007 incompleta al {corte}: falta la revisión de precios o los márgenes mínimos')
    r = revision[0].metadata
    ids = tuple(sorted(f.id for f in fragmentos if f.seccion == 'Revisión de precios'))
    return Reglas(float(r['aumento_costo_pct_mayor_a']), int(r['plazo_revision_dias_habiles']), minimos, ids,
                  min(f.vigente_desde for f in fragmentos))


def _reglas(snapshot, dia: date) -> Reglas | None:
    clave = f'margen:reglas:{dia}'
    if clave not in snapshot.cache:
        snapshot.cache[clave] = reglas(dia)
    return snapshot.cache[clave]


def _minimo(r: Reglas, linea: str) -> float:
    if linea not in r.minimos:
        raise PoliticaInvalida(f'OPE-POL-007 no define margen mínimo para la línea {linea}')
    return r.minimos[linea]



def episodio_alza(proveedor: str, fecha: date) -> str:
    return f'margen:costo:{proveedor}:{fecha}'


def episodio_precio(sku: str, precio: float) -> str:
    return f'margen:precio:{sku}:{round(precio)}'


def episodio_linea(linea: str, desde: date) -> str:
    return f'margen:linea:{linea}:{desde}'


def episodio_deriva(linea: str, corte: date) -> str:
    return f'margen:deriva:{linea}:{corte:%Y-%m}'


def episodio_minimo(linea: str, corte: date) -> str:
    return f'margen:minimo:{linea}:{corte:%Y-%m}'


def partes(episodio: str) -> tuple[str, str, str]:
    """(clase, entidad, fecha o precio) de un episodio margen:<clase>:<entidad>:<valor>."""
    _, clase, resto = episodio.split(':', 2)
    entidad, valor = resto.rsplit(':', 1)
    return clase, entidad, valor



def _t(snapshot) -> pd.DataFrame:
    """Líneas no canceladas con lista vigente, precio fuera de lista, margen y proveedor del SKU."""
    if 'margen:lineas' not in snapshot.cache:
        t = _lineas(snapshot).copy()
        t['proveedor_id'] = t.sku.map(_productos(snapshot).proveedor_id)
        t['costo_total'] = t.cantidad*t.costo_unitario
        t['bajo_lista'] = t.precio_unitario < t.lista_vigente-TOLERANCIA_PRECIO
        r = reglas_descuentos(snapshot.corte)
        if r is None or t.empty:
            t['valor_tope'] = t.valor_neto
        else:
            marca = t.aprobacion_especial.astype(str).str.strip().str.upper() == r.marca
            tope = t.segmento.map({k: v[0] for k, v in r.topes.items()})                 .where(~marca, t.segmento.map({k: v[1] for k, v in r.topes.items()}))
            exceso = tope.notna() & (t.descuento_pct > tope)
            t['valor_tope'] = t.valor_neto.where(~exceso, t.cantidad*t.precio_unitario*(1-tope/100))
        snapshot.cache['margen:lineas'] = t
    return snapshot.cache['margen:lineas']


def _productos(snapshot) -> pd.DataFrame:
    """Línea y proveedor por SKU. Salen de las ventas: v_costos_historicos no trae el proveedor."""
    if 'margen:productos' not in snapshot.cache:
        filas = {r['sku']: (r.get('linea'), r.get('proveedor_id')) for r in snapshot.lineas}
        for r in snapshot.costos:
            if r['sku'] not in filas and r.get('proveedor_id'):
                filas[r['sku']] = (None, r['proveedor_id'])
        snapshot.cache['margen:productos'] = pd.DataFrame(
            [{'sku': s, 'linea': l, 'proveedor_id': p} for s, (l, p) in filas.items()],
            columns=['sku', 'linea', 'proveedor_id']).set_index('sku')
    return snapshot.cache['margen:productos']


def _vigencias(filas, columna: str) -> pd.DataFrame:
    df = pd.DataFrame(list(filas), columns=['sku', 'fecha_vigencia', columna])
    df['fecha_vigencia'] = pd.to_datetime(df.fecha_vigencia.astype(str).str[:10])
    df[columna] = pd.to_numeric(df[columna])
    return df.sort_values(['sku', 'fecha_vigencia']).drop_duplicates(['sku', 'fecha_vigencia'], keep='last') \
        .reset_index(drop=True)


def _costos(snapshot) -> pd.DataFrame:
    if 'margen:costos' not in snapshot.cache:
        c = _vigencias(snapshot.costos, 'costo_unitario')
        c['costo_anterior'] = c.groupby('sku').costo_unitario.shift()
        c['alza_pct'] = (100*(c.costo_unitario/c.costo_anterior-1)).round(6)
        snapshot.cache['margen:costos'] = c
    return snapshot.cache['margen:costos']


def _listas(snapshot) -> pd.DataFrame:
    if 'margen:listas' not in snapshot.cache:
        snapshot.cache['margen:listas'] = _vigencias(snapshot.precios, 'precio_lista')
    return snapshot.cache['margen:listas']


def _vigente(tabla: pd.DataFrame, columna: str, sku: str, dia: date):
    """(valor, fecha de vigencia) del registro vigente al día; (None, None) si no hay ninguno."""
    filas = tabla[(tabla.sku == sku) & (tabla.fecha_vigencia <= pd.Timestamp(dia))]
    if filas.empty:
        return None, None
    ultima = filas.iloc[-1]
    return float(ultima[columna]), ultima.fecha_vigencia.date()


def _entre(t: pd.DataFrame, desde: date, hasta: date) -> pd.DataFrame:
    return t[(t.fecha >= pd.Timestamp(desde)) & (t.fecha <= pd.Timestamp(hasta))]


def _pct(parte, total) -> float | None:
    return round(100*float(parte)/float(total), 1) if total else None


def _margen(ventas, costo) -> float | None:
    return round(100*(1-float(costo)/float(ventas)), 2) if ventas else None


def _nativo(v):
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        return None if math.isnan(v) else float(v)
    if isinstance(v, pd.Timestamp):
        return v.date()
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def _filas(registros: list[dict]) -> list[dict]:
    return [{k: _nativo(v) for k, v in r.items()} for r in registros]


def _arriba10(valor: float) -> float:
    """Precio de lista redondeado hacia arriba a decenas, como las listas del kit."""
    return float(math.ceil(valor/10-1e-9)*10)


def _ritmo(snapshot, sku: str, corte: date) -> dict:
    """Unidades y precio neto de los últimos 28 días; el ritmo mensual se lleva a 30 días."""
    clave = f'margen:reciente:{corte}'
    if clave not in snapshot.cache:
        snapshot.cache[clave] = _entre(_t(snapshot), corte-timedelta(days=DIAS_RITMO-1), corte)
    t = snapshot.cache[clave]
    s = t[t.sku == sku]
    unidades = float(s.cantidad.sum()); ventas = float(s.valor_neto.sum()); bruto = float(s.bruto_lista.sum())
    return {'unidades_28d': unidades, 'unidades_30d': round(unidades*30/DIAS_RITMO, 1),
            'ventas_28d_cop': round(ventas),
            'precio_neto_cop': round(ventas/unidades, 2) if unidades else None,
            'descuento_28d_pct': round(100*(1-ventas/bruto), 2) if bruto else None}



def alzas(snapshot) -> list[dict]:
    """Alzas de costo mayores al umbral de PRECIO-001, agrupadas por proveedor y fecha, con su plazo hábil."""
    if 'margen:alzas' in snapshot.cache:
        return snapshot.cache['margen:alzas']
    corte = snapshot.corte
    c = _costos(snapshot)
    eventos = []
    candidatas = c[c.alza_pct.notna() & (c.fecha_vigencia <= pd.Timestamp(corte))].copy()
    candidatas['proveedor_id'] = candidatas.sku.map(_productos(snapshot).proveedor_id)
    for (proveedor, fecha), g in candidatas.dropna(subset=['proveedor_id']).groupby(['proveedor_id', 'fecha_vigencia']):
        dia = fecha.date()
        r = _reglas(snapshot, dia)
        if r is None:
            continue
        g = g[g.alza_pct > r.umbral_alza_pct]
        if g.empty:
            continue
        limite = sumar_dias_habiles(dia, r.plazo_dias_habiles)
        filas = [_fila_alza(snapshot, x, dia, limite, r) for x in g.itertuples()]
        revisadas = all(f['lista_revisada'] for f in filas)
        estado = 'revisada' if revisadas else 'vencida' if corte > limite else 'en_plazo'
        eventos.append({
            'proveedor_id': proveedor, 'fecha_alza': dia, 'fecha_limite': limite, 'estado': estado,
            'dias_habiles_restantes': dias_habiles_entre(corte, limite) if corte < limite else 0,
            'skus': [f['sku'] for f in filas], 'lineas': sorted({f['linea'] for f in filas if f['linea']}),
            'alza_max_pct': max(f['alza_pct'] for f in filas),
            'margen_perdido_mes_cop': sum(f['margen_perdido_mes_cop'] for f in filas),
            'ventas_bajo_costo': sum(f['lineas_bajo_costo_desde_alza'] for f in filas),
            'politica': list(r.ids), 'filas': filas})
    snapshot.cache['margen:alzas'] = sorted(eventos, key=lambda e: (e['fecha_alza'], e['proveedor_id']))
    return snapshot.cache['margen:alzas']


def _fila_alza(snapshot, x, dia: date, limite: date, r: Reglas) -> dict:
    corte = snapshot.corte
    linea = _productos(snapshot).linea.get(x.sku)
    minimo = _minimo(r, linea) if linea else None
    costo_vigente, _ = _vigente(_costos(snapshot), 'costo_unitario', x.sku, corte)
    lista_antes, _ = _vigente(_listas(snapshot), 'precio_lista', x.sku, dia-timedelta(days=1))
    lista, fecha_lista = _vigente(_listas(snapshot), 'precio_lista', x.sku, corte)
    ritmo = _ritmo(snapshot, x.sku, corte)
    neto = ritmo['precio_neto_cop']
    t = _t(snapshot)
    desde_alza = t[(t.sku == x.sku) & (t.fecha >= pd.Timestamp(dia))]
    bajo_costo = desde_alza[desde_alza.margen_cop < 0]
    revisada = fecha_lista is not None and fecha_lista >= dia
    return {
        'sku': x.sku, 'linea': linea, 'fecha_alza': dia,
        'costo_anterior_cop': float(x.costo_anterior), 'costo_nuevo_cop': float(x.costo_unitario),
        'alza_pct': round(float(x.alza_pct), 1), 'costo_vigente_cop': costo_vigente,
        'lista_vigente_cop': lista, 'fecha_lista': fecha_lista, 'lista_revisada': revisada,
        'precio_neto_cop': neto, 'descuento_28d_pct': ritmo['descuento_28d_pct'],
        'margen_lista_antes_pct': _margen(lista_antes, x.costo_anterior) if lista_antes else None,
        'margen_lista_ahora_pct': _margen(lista, costo_vigente) if lista else None,
        'margen_neto_antes_pct': _margen(neto, x.costo_anterior) if neto else None,
        'margen_neto_ahora_pct': _margen(neto, costo_vigente) if neto else None,
        'margen_minimo_pct': minimo, 'unidades_30d': ritmo['unidades_30d'],
        'margen_perdido_mes_cop': round((float(x.costo_unitario)-float(x.costo_anterior))*ritmo['unidades_30d']),
        'lineas_bajo_costo_desde_alza': len(bajo_costo),
        'perdida_bajo_costo_cop': round(float(-bajo_costo.margen_cop.sum())),
        'fecha_limite': limite,
        'dias_habiles_restantes': dias_habiles_entre(corte, limite) if corte < limite else 0,
        'estado_revision': 'revisada' if revisada else 'vencida' if corte > limite else 'en_plazo'}



def deriva(snapshot) -> list[dict]:
    """SKU cuyo costo vigente supera en más del umbral al costo de la fecha de su última lista (lectura acumulada)."""
    if 'margen:deriva' in snapshot.cache:
        return snapshot.cache['margen:deriva']
    corte = snapshot.corte
    r = _reglas(snapshot, corte)
    filas = []
    if r is not None:
        cubiertos = {s for e in alzas(snapshot) if e['estado'] != 'revisada' for s in e['skus']}
        hasta = pd.Timestamp(corte)
        costos, listas = _costos(snapshot), _listas(snapshot)
        listas = listas[listas.fecha_vigencia <= hasta].groupby('sku').last()
        vigentes = costos[costos.fecha_vigencia <= hasta].groupby('sku').costo_unitario.last()
        referencia = pd.merge_asof(listas.reset_index().sort_values('fecha_vigencia'),
                                   costos[['sku', 'fecha_vigencia', 'costo_unitario']].sort_values('fecha_vigencia'),
                                   on='fecha_vigencia', by='sku', direction='backward').set_index('sku').costo_unitario
        acumulado = (100*(vigentes/referencia-1)).round(6)
        productos = _productos(snapshot)
        for sku in sorted(acumulado[acumulado > r.umbral_alza_pct].index.difference(list(cubiertos))):
            linea = productos.linea.get(sku)
            if not linea:
                continue
            vigente, base, lista = float(vigentes[sku]), float(referencia[sku]), float(listas.precio_lista[sku])
            ritmo = _ritmo(snapshot, sku, corte)
            filas.append({'sku': sku, 'linea': linea, 'proveedor_id': productos.proveedor_id.get(sku),
                          'fecha_lista': listas.fecha_vigencia[sku].date(), 'costo_referencia_cop': base,
                          'costo_vigente_cop': vigente, 'alza_acumulada_pct': round(float(acumulado[sku]), 2),
                          'lista_vigente_cop': lista, 'margen_lista_pct': _margen(lista, vigente),
                          'margen_minimo_pct': _minimo(r, linea), 'unidades_30d': ritmo['unidades_30d'],
                          'margen_perdido_mes_cop': round((vigente-base)*ritmo['unidades_30d'])})
    snapshot.cache['margen:deriva'] = filas
    return filas



def _patrones(t: pd.DataFrame) -> list[dict]:
    filas = []
    bajo = t[t.bajo_lista]
    for (sku, precio), g in bajo.groupby(['sku', bajo.precio_unitario.round()]):
        esperado = g.cantidad*g.lista_vigente*(1-g.descuento_pct/100)
        filas.append({
            'sku': sku, 'linea': g.linea.iloc[0], 'precio_unitario_cop': float(precio),
            'lista_vigente_cop': float(g.lista_vigente.iloc[-1]), 'costo_unitario_cop': float(g.costo_unitario.iloc[-1]),
            'descuento_registrado_max_pct': float(g.descuento_pct.max()),
            'descuento_efectivo_pct': round(float(100*(1-g.valor_neto.sum()/g.bruto_lista.sum())), 1),
            'lineas': len(g), 'unidades': float(g.cantidad.sum()),
            'vendedores': ', '.join(sorted(g.vendedor_id.dropna().unique())),
            'numero_vendedores': int(g.vendedor_id.nunique()), 'clientes': int(g.cliente_id.nunique()),
            'ventas_cop': round(float(g.valor_neto.sum())), 'margen_cop': round(float(g.margen_cop.sum())),
            'margen_pct': _margen(g.valor_neto.sum(), g.costo_total.sum()),
            'lineas_bajo_costo': int((g.margen_cop < 0).sum()),
            'fuga_cop': round(float((esperado-g.valor_neto).sum())),
            'desde': g.fecha.min().date(), 'hasta': g.fecha.max().date()})
    return filas


def precios_fuera_lista(snapshot) -> list[dict]:
    """Ventas de los últimos 7 días bajo la lista vigente por un precio unitario distinto, por SKU y precio."""
    if 'margen:precios' not in snapshot.cache:
        corte = snapshot.corte
        filas = _patrones(_entre(_t(snapshot), corte-timedelta(days=VENTANA_DIAS-1), corte)) \
            if _reglas(snapshot, corte) is not None else []
        for f in filas:
            f['fuga_mensual_cop'] = round(f['fuga_cop']*30/VENTANA_DIAS)
        snapshot.cache['margen:precios'] = filas
    return snapshot.cache['margen:precios']



def _diario(snapshot) -> pd.DataFrame:
    if 'margen:diario' not in snapshot.cache:
        t = _t(snapshot)
        snapshot.cache['margen:diario'] = t.groupby(['linea', 'fecha'])[['valor_neto', 'costo_total']].sum()
    return snapshot.cache['margen:diario']


def _ventana(diario: pd.DataFrame, linea: str, hasta: date, dias: int = VENTANA_DIAS) -> tuple[float, float]:
    if linea not in diario.index.get_level_values(0):
        return 0.0, 0.0
    d = diario.loc[linea]
    d = d[(d.index > pd.Timestamp(hasta-timedelta(days=dias))) & (d.index <= pd.Timestamp(hasta))]
    return float(d.valor_neto.sum()), float(d.costo_total.sum())


def serie_linea(snapshot, linea: str, ventanas: int = VENTANAS_SERIE) -> list[dict]:
    """Margen de ventanas consecutivas de 7 días que terminan en el corte, de la más antigua a la más reciente."""
    diario = _diario(snapshot)
    r = _reglas(snapshot, snapshot.corte)
    filas = []
    for k in reversed(range(ventanas)):
        fin = snapshot.corte-timedelta(days=VENTANA_DIAS*k)
        ventas, costo = _ventana(diario, linea, fin)
        filas.append({'fecha': fin, 'margen_pct': _margen(ventas, costo),
                      'margen_minimo_pct': _minimo(r, linea) if r else None, 'ventas_cop': round(ventas)})
    return filas


def kpi_lineas(snapshot) -> list[dict]:
    """Regla de metricas.yaml por línea: margen de 7 días frente al promedio de las 8 ventanas previas."""
    if 'margen:kpi' in snapshot.cache:
        return snapshot.cache['margen:kpi']
    corte = snapshot.corte
    r = _reglas(snapshot, corte)
    t = _t(snapshot)
    diario = _diario(snapshot)
    inicio = t.fecha.min().date() if len(t) else corte
    costos = _costos(snapshot)
    vigente = costos[costos.fecha_vigencia <= pd.Timestamp(corte)].groupby('sku').costo_unitario.last()
    reciente = _entre(t, corte-timedelta(days=DIAS_RITMO-1), corte)
    filas = []
    for linea in sorted(t.linea.dropna().unique()) if r is not None else []:
        ventas, costo = _ventana(diario, linea, corte)
        base = [_margen(*_ventana(diario, linea, corte-timedelta(days=VENTANA_DIAS*k)))
                for k in range(1, VENTANAS_BASE+1)]
        completa = inicio <= corte-timedelta(days=VENTANA_DIAS*(VENTANAS_BASE+1)-1) and None not in base
        actual = _margen(ventas, costo)
        media = round(float(np.mean(base)), 2) if completa else None
        desviacion = round(float(np.std(base, ddof=1)), 2) if completa else None
        caida = round(media-actual, 2) if completa and actual is not None else None
        r28 = reciente[reciente.linea == linea]
        proyectado_costo = float((r28.cantidad*r28.sku.map(vigente).fillna(r28.costo_unitario)).sum())
        minimo = _minimo(r, linea)
        m28 = _margen(r28.valor_neto.sum(), r28.costo_total.sum())
        estado = ('sin_datos' if actual is None or not completa else 'caida' if caida > CAIDA_PP
                  else 'bajo_minimo' if m28 is not None and m28 < minimo else 'normal')
        filas.append({
            'linea': linea, 'margen_7d_pct': actual, 'base_8_ventanas_pct': media, 'caida_pp': caida,
            'desviacion_base_pp': desviacion,
            'z': round(caida/desviacion, 1) if caida is not None and desviacion else None,
            'margen_28d_pct': m28, 'margen_proyectado_pct': _margen(r28.valor_neto.sum(), proyectado_costo),
            'margen_minimo_pct': minimo, 'ventas_7d_cop': round(ventas),
            'ventas_28d_cop': round(float(r28.valor_neto.sum())),
            'margen_perdido_mes_cop': round(caida/100*ventas*30/VENTANA_DIAS) if caida and caida > 0 else 0,
            'brecha_minimo_mes_cop': round((minimo-m28)/100*float(r28.valor_neto.sum())*30/DIAS_RITMO)
                if m28 is not None and m28 < minimo else 0,
            'estado': estado})
    snapshot.cache['margen:kpi'] = filas
    return filas


def puente(t: pd.DataFrame, base: tuple[date, date], periodo: tuple[date, date]) -> dict | None:
    """Descompone la variación del margen (puntos) entre dos periodos; la suma es exacta.

    Mezcla: (w1−w0)(m0_i−M0) para SKU presentes en ambos periodos y w(m_i−M0) para los que entran o salen.
    Tasa: costo −(c1−c0)/p1 y precio c0/p0−c0/p1; el precio se reparte entre lista, precio fuera de lista,
    descuento hasta el tope y descuento sobre el tope de COM-POL-002 según su peso en ln(p1/p0). w es la
    participación en ventas netas; c y p son costo y precio por unidad.
    """
    def agregado(x):
        x = x.assign(lista=x.cantidad*x.lista_vigente, unitario=x.cantidad*x.precio_unitario)
        return x.groupby('sku')[['cantidad', 'valor_neto', 'costo_total', 'lista', 'unitario', 'valor_tope']].sum() \
            .query('cantidad > 0 and valor_neto > 0')
    g0, g1 = agregado(_entre(t, *base)), agregado(_entre(t, *periodo))
    if g0.empty or g1.empty:
        return None
    v0, v1 = g0.valor_neto.sum(), g1.valor_neto.sum()
    m0_total, m1_total = 1-g0.costo_total.sum()/v0, 1-g1.costo_total.sum()/v1
    w0, w1 = g0.valor_neto/v0, g1.valor_neto/v1
    m0, m1 = 1-g0.costo_total/g0.valor_neto, 1-g1.costo_total/g1.valor_neto
    skus = g0.index.union(g1.index)
    aporte = pd.DataFrame(0.0, index=skus, columns=list(COMPONENTES))
    ambos = g0.index.intersection(g1.index)
    aporte.loc[g1.index.difference(g0.index), 'mezcla'] = (w1*(m1-m0_total)).reindex(g1.index.difference(g0.index))
    aporte.loc[g0.index.difference(g1.index), 'mezcla'] = -(w0*(m0-m0_total)).reindex(g0.index.difference(g1.index))
    if len(ambos):
        a, b, wa, wb = g0.loc[ambos], g1.loc[ambos], w0.loc[ambos], w1.loc[ambos]
        c0, c1 = a.costo_total/a.cantidad, b.costo_total/b.cantidad
        p0, p1 = a.valor_neto/a.cantidad, b.valor_neto/b.cantidad
        aporte.loc[ambos, 'mezcla'] = (wb-wa)*(m0.loc[ambos]-m0_total)
        aporte.loc[ambos, 'costo'] = -wb*(c1-c0)/p1
        precio = wb*(c0/p0-c0/p1)
        log_p = np.log(p1/p0)
        partes_log = {'lista': np.log((b.lista/b.cantidad)/(a.lista/a.cantidad)),
                      'fuera_lista': np.log((b.unitario/b.lista)/(a.unitario/a.lista))}
        partes_log['descuento'] = np.log((b.valor_tope/b.unitario)/(a.valor_tope/a.unitario))
        partes_log['descuento_fuera_politica'] = log_p-partes_log['lista']-partes_log['fuera_lista']-partes_log['descuento']
        for nombre, parte in partes_log.items():
            aporte.loc[ambos, nombre] = np.where(np.abs(log_p) > 1e-12, precio*parte/log_p.where(np.abs(log_p) > 1e-12, 1), 0)
    aporte = 100*aporte
    aporte['total'] = aporte.sum(axis=1)
    return {'base_desde': base[0], 'base_hasta': base[1], 'periodo_desde': periodo[0], 'periodo_hasta': periodo[1],
            'margen_base_pct': round(float(100*m0_total), 2), 'margen_periodo_pct': round(float(100*m1_total), 2),
            'variacion_pp': round(float(100*(m1_total-m0_total)), 2),
            **{f'{k}_pp': round(float(aporte[k].sum()), 2) for k in COMPONENTES},
            'ventas_base_cop': round(float(v0)), 'ventas_periodo_cop': round(float(v1)), 'por_sku': aporte}


def explicacion(p: dict, causas: list[tuple[str, set[str] | None, tuple[str, ...]]]) -> dict:
    """Parte de la caída que explican las causas ya detectadas, juntas y por separado.

    Una causa de SKU (alza, precio fuera de lista) aporta todo el puente de sus SKU: el alza baja el margen del
    SKU y, con él, el efecto de mezcla de venderlo más. La de descuentos aporta solo el exceso sobre el tope. Un
    par SKU-componente no se cuenta dos veces. La caída queda explicada si lo que queda sin causa ya no supera
    el umbral de la regla de metricas.yaml: una alerta nueva no tendría una caída propia que mostrar.
    """
    variacion = p['variacion_pp']
    if variacion >= 0:
        return {'explicada': False, 'parte': None, 'residuo_pp': None, 'causas': []}
    por_sku, usados, detalle = p['por_sku'], set(), []
    for episodio, skus, componentes in causas:
        indice = por_sku.index if skus is None else por_sku.index.intersection(list(skus))
        pares = [(s, c) for s in indice for c in componentes if (s, c) not in usados]
        usados |= set(pares)
        aporte = float(sum(por_sku.at[s, c] for s, c in pares))
        if aporte < 0:
            detalle.append({'episodio': episodio, 'componente': '+'.join(componentes) if len(componentes) < len(COMPONENTES)
                            else 'sku', 'aporte_pp': round(aporte, 2), 'parte': round(float(aporte/variacion), 2)})
    detalle.sort(key=lambda c: -c['parte'])
    explicado = sum(c['aporte_pp'] for c in detalle)
    residuo = round(float(explicado-variacion), 2)
    return {'explicada': bool(detalle) and residuo <= CAIDA_PP, 'residuo_pp': residuo, 'causas': detalle,
            'parte': round(float(explicado/variacion), 2) if detalle else 0.0}


def causas_activas(snapshot) -> list[tuple[str, set[str] | None, tuple[str, ...]]]:
    """Causas detectadas que pueden explicar una caída: alzas pendientes o dentro de la ventana de comparación
    (una lista revisada cumple la política, pero el alza sigue explicando el margen más bajo), precios fuera de
    lista de los últimos 7 días y descuentos sobre el tope, que vigila el control semanal de descuentos."""
    reciente = snapshot.corte-timedelta(days=VENTANA_DIAS*(VENTANAS_BASE+1)-1)
    causas = [*((episodio_alza(e['proveedor_id'], e['fecha_alza']), set(e['skus']), COMPONENTES)
                for e in alzas(snapshot) if e['estado'] != 'revisada' or e['fecha_alza'] >= reciente),
              *((episodio_precio(p['sku'], p['precio_unitario_cop']), {p['sku']}, COMPONENTES)
                for p in precios_fuera_lista(snapshot))]
    if reglas_descuentos(snapshot.corte) is not None:
        causas.append((DESCUENTOS, None, ('descuento_fuera_politica',)))
    return causas


def _periodos_kpi(corte: date) -> tuple[tuple[date, date], tuple[date, date]]:
    fin_base = corte-timedelta(days=VENTANA_DIAS)
    return (fin_base-timedelta(days=VENTANA_DIAS*VENTANAS_BASE-1), fin_base), \
        (corte-timedelta(days=VENTANA_DIAS-1), corte)


def puente_linea(snapshot, linea: str, base=None, periodo=None) -> dict | None:
    base_kpi, periodo_kpi = _periodos_kpi(snapshot.corte)
    t = _t(snapshot)
    return puente(t[t.linea == linea], base or base_kpi, periodo or periodo_kpi)


def control_margen(snapshot) -> dict | None:
    """Estado del margen al corte: líneas, revisiones de precio, deriva y precios fuera de lista."""
    corte = snapshot.corte
    r = _reglas(snapshot, corte)
    if r is None:
        return None
    causas = causas_activas(snapshot)
    lineas = []
    for fila in kpi_lineas(snapshot):
        fila = {**fila, 'explicada_por_episodio': None, 'parte_explicada': None, 'residuo_pp': None, 'causas_explicacion': [],
                'serie': serie_linea(snapshot, fila['linea'])}
        if fila['estado'] == 'caida':
            p = puente_linea(snapshot, fila['linea'])
            if p is not None:
                x = explicacion(p, causas)
                fila['parte_explicada'], fila['causas_explicacion'] = x['parte'], x['causas']
                fila['residuo_pp'] = x['residuo_pp']
                if x['explicada']:
                    fila['explicada_por_episodio'] = x['causas'][0]['episodio']
        elif fila['estado'] == 'bajo_minimo':
            skus_linea = set(_productos(snapshot).index[_productos(snapshot).linea == fila['linea']])
            fila['explicada_por_episodio'] = next((e for e, skus, _ in causas if skus and skus & skus_linea), None)
        lineas.append(fila)
    return {'fecha_corte': corte, 'politica': list(r.ids), 'umbral_caida_pp': CAIDA_PP,
            'umbral_alza_pct': r.umbral_alza_pct, 'plazo_dias_habiles': r.plazo_dias_habiles,
            'lineas': lineas, 'revisiones': alzas(snapshot), 'deriva': deriva(snapshot),
            'precios_fuera_lista': precios_fuera_lista(snapshot)}



def opciones_precio(snapshot, filas_alza: list[dict]) -> list[dict]:
    """Por SKU: piso de margen mínimo, precio que restaura el margen previo y costo objetivo para negociar.

    El volumen se mantiene constante (cota superior) y se añade una banda con elasticidad 1 y 2, que es un
    supuesto declarado, no una estimación del kit. Ningún precio queda bajo costo ÷ (1 − margen mínimo).
    """
    opciones = []
    for f in filas_alza:
        neto, costo, minimo = f['precio_neto_cop'], f['costo_vigente_cop'], f['margen_minimo_pct']
        lista, unidades = f['lista_vigente_cop'], f['unidades_30d']
        if not neto or not costo or not lista or minimo is None:
            continue
        factor = neto/lista
        piso_neto = costo/(1-minimo/100)
        previo = f['margen_neto_antes_pct']
        objetivo_previo = costo/(1-previo/100) if previo is not None and previo < 100 else piso_neto
        lista_piso = max(lista, _arriba10(piso_neto/factor))
        lista_previo = max(lista_piso, _arriba10(objetivo_previo/factor))
        sin_ajuste = (neto-costo)*unidades
        fila = {'sku': f['sku'], 'linea': f['linea'], 'costo_vigente_cop': costo, 'precio_neto_cop': neto,
                'lista_vigente_cop': lista, 'descuento_28d_pct': f['descuento_28d_pct'], 'margen_minimo_pct': minimo,
                'margen_neto_ahora_pct': f['margen_neto_ahora_pct'], 'margen_neto_antes_pct': previo,
                'unidades_30d': unidades, 'margen_mes_sin_ajuste_cop': round(sin_ajuste),
                'costo_objetivo_cop': math.floor(neto*(1-minimo/100))}
        for nombre, nueva_lista in (('piso', lista_piso), ('previo', lista_previo)):
            nuevo_neto = nueva_lista*factor
            fila[f'lista_{nombre}_cop'] = nueva_lista
            fila[f'aumento_{nombre}_pct'] = round(100*(nueva_lista/lista-1), 1)
            fila[f'margen_{nombre}_pct'] = _margen(nuevo_neto, costo)
            fila[f'recuperacion_{nombre}_mes_cop'] = round((nuevo_neto-neto)*unidades)
            for e in ELASTICIDADES:
                q = unidades*(nuevo_neto/neto)**-e
                fila[f'recuperacion_{nombre}_e{e:g}_mes_cop'] = round((nuevo_neto-costo)*q-sin_ajuste)
        assert fila['lista_piso_cop']*factor >= piso_neto-1e-6, 'Un precio propuesto quedó bajo el margen mínimo'
        opciones.append(fila)
    return opciones



def _parametros(snapshot, **extra) -> dict:
    return {**{k: str(v) for k, v in extra.items()}, 'data_version': snapshot.version, 'formula_version': VERSION}


def _consultas_linea(snapshot, linea: str, parametros: dict, base=None, periodo=None) -> list:
    consultas = [evidencia('serie_margen_linea', snapshot.corte, _filas(serie_linea(snapshot, linea)),
                           {**parametros, 'linea': linea})]
    p = puente_linea(snapshot, linea, base, periodo)
    resumen, por_sku = [], []
    if p is not None:
        resumen = [{'linea': linea, **{k: v for k, v in p.items() if k != 'por_sku'}}]
        productos = _productos(snapshot)
        top = p['por_sku'].reindex(p['por_sku'].total.abs().sort_values(ascending=False).index).head(8)
        por_sku = [{'sku': s, 'linea': linea, 'proveedor_id': productos.proveedor_id.get(s),
                    **{f'{k}_pp': round(float(v[k]), 2) for k in (*COMPONENTES, 'total')}} for s, v in top.iterrows()]
    consultas.append(evidencia('puente_margen_linea', snapshot.corte, _filas(resumen), {**parametros, 'linea': linea}))
    consultas.append(evidencia('puente_margen_sku', snapshot.corte, _filas(por_sku), {**parametros, 'linea': linea}))
    return consultas


def _proyeccion(snapshot, lineas: list[str], skus: set[str]) -> list[dict]:
    t = _entre(_t(snapshot), snapshot.corte-timedelta(days=DIAS_RITMO-1), snapshot.corte)
    kpi = {k['linea']: k for k in kpi_lineas(snapshot)}
    filas = []
    for linea in lineas:
        k = kpi.get(linea)
        if not k:
            continue
        propias = t[t.linea == linea]
        filas.append({'linea': linea, 'margen_28d_pct': k['margen_28d_pct'],
                      'margen_proyectado_pct': k['margen_proyectado_pct'], 'margen_minimo_pct': k['margen_minimo_pct'],
                      'diferencia_minimo_pp': round(k['margen_proyectado_pct']-k['margen_minimo_pct'], 2)
                          if k['margen_proyectado_pct'] is not None else None,
                      'ventas_28d_cop': k['ventas_28d_cop'],
                      'participacion_skus_afectados_pct': _pct(propias[propias.sku.isin(skus)].valor_neto.sum(),
                                                               propias.valor_neto.sum())})
    return filas


def evidencia_alza(snapshot, proveedor: str, fecha_alza: date) -> list:
    evento = next((e for e in alzas(snapshot) if e['proveedor_id'] == proveedor and e['fecha_alza'] == fecha_alza), None)
    if evento is None:
        raise ValueError(f'No hay un alza de costo de {proveedor} el {fecha_alza} sobre el umbral de la política')
    parametros = _parametros(snapshot, proveedor_id=proveedor, fecha_alza=fecha_alza)
    consultas = [
        evidencia('revision_precio_proveedor', snapshot.corte, _filas(evento['filas']), parametros),
        evidencia('margen_proyectado_linea', snapshot.corte,
                  _filas(_proyeccion(snapshot, evento['lineas'], set(evento['skus']))), parametros),
        evidencia('opciones_precio', snapshot.corte, _filas(opciones_precio(snapshot, evento['filas'])), parametros)]
    base = (fecha_alza-timedelta(days=VENTANA_DIAS*VENTANAS_BASE), fecha_alza-timedelta(days=1))
    for linea in evento['lineas']:
        consultas += _consultas_linea(snapshot, linea, parametros, base, (fecha_alza, snapshot.corte))
    return consultas


def evidencia_precio(snapshot, sku: str, precio: float) -> list:
    corte = snapshot.corte
    t = _t(snapshot)
    propias = _entre(t[t.sku == sku], corte-timedelta(days=DIAS_PATRON-1), corte)
    patron = propias[propias.bajo_lista & (propias.precio_unitario.round() == round(precio))]
    if patron.empty:
        raise ValueError(f'{sku} no tiene ventas a {precio} bajo la lista en los últimos {DIAS_PATRON} días')
    parametros = _parametros(snapshot, sku=sku, precio_unitario=round(precio))
    resumen = _patrones(patron)[0]
    reciente = [p for p in precios_fuera_lista(snapshot) if p['sku'] == sku and round(p['precio_unitario_cop']) == round(precio)]
    resumen['fuga_mensual_cop'] = reciente[0]['fuga_mensual_cop'] if reciente else 0
    resumen['activo_ultimos_7_dias'] = bool(reciente)
    vendedores = []
    for v, g in patron.groupby('vendedor_id'):
        vendedores.append({'vendedor_id': v, 'sku': sku, 'region': g.region.mode().iloc[0] if g.region.notna().any() else None,
                           'lineas': len(g), 'unidades': float(g.cantidad.sum()),
                           'ventas_cop': round(float(g.valor_neto.sum())), 'margen_cop': round(float(g.margen_cop.sum())),
                           'lineas_bajo_costo': int((g.margen_cop < 0).sum()), 'clientes': int(g.cliente_id.nunique()),
                           'desde': g.fecha.min().date(), 'hasta': g.fecha.max().date()})
    diario = []
    for dia, g in propias.groupby('fecha'):
        diario.append({'fecha': dia.date(), 'precio_promedio_cop': round(float((g.cantidad*g.precio_unitario).sum()/g.cantidad.sum()), 2),
                       'lista_vigente_cop': float(g.lista_vigente.iloc[-1]), 'costo_unitario_cop': float(g.costo_unitario.iloc[-1]),
                       'unidades': float(g.cantidad.sum()), 'lineas_fuera_lista': int(g.bajo_lista.sum())})
    linea = resumen['linea']
    return [evidencia('precio_fuera_lista_sku', corte, _filas([resumen]), parametros),
            evidencia('precio_fuera_lista_vendedor', corte, _filas(vendedores), parametros),
            evidencia('serie_precio_sku', corte, _filas(diario), parametros),
            *_consultas_linea(snapshot, linea, parametros)]


def evidencia_linea(snapshot, linea: str) -> list:
    k = next((f for f in kpi_lineas(snapshot) if f['linea'] == linea), None)
    if k is None:
        raise ValueError(f'No hay ventas de la línea {linea} al corte')
    parametros = _parametros(snapshot, linea=linea)
    return [evidencia('kpi_margen_linea', snapshot.corte, _filas([k]), parametros),
            evidencia('margen_proyectado_linea', snapshot.corte, _filas(_proyeccion(snapshot, [linea], set())), parametros),
            *_consultas_linea(snapshot, linea, parametros)]


def evidencia_deriva(snapshot, linea: str) -> list:
    filas = [f for f in deriva(snapshot) if f['linea'] == linea]
    if not filas:
        raise ValueError(f'La línea {linea} no tiene SKU con costo acumulado sobre el umbral desde su última lista')
    parametros = _parametros(snapshot, linea=linea)
    return [evidencia('deriva_costos_linea', snapshot.corte, _filas(filas), parametros),
            evidencia('margen_proyectado_linea', snapshot.corte,
                      _filas(_proyeccion(snapshot, [linea], {f['sku'] for f in filas})), parametros),
            evidencia('serie_margen_linea', snapshot.corte, _filas(serie_linea(snapshot, linea)), parametros)]


def evidencia_episodio(snapshot, episodio: str) -> list:
    clase, entidad, valor = partes(episodio)
    if clase == 'costo':
        return evidencia_alza(snapshot, entidad, date.fromisoformat(valor))
    if clase == 'precio':
        return evidencia_precio(snapshot, entidad, float(valor))
    if clase == 'deriva':
        return evidencia_deriva(snapshot, entidad)
    if clase in ('linea', 'minimo'):
        return evidencia_linea(snapshot, entidad)
    raise ValueError(f'Episodio de margen desconocido: {episodio}')



def costo_vigente(snapshot, sku: str, dia: date) -> float | None:
    return _vigente(_costos(snapshot), 'costo_unitario', sku, dia)[0]


def lista_vigente(snapshot, sku: str, dia: date) -> float | None:
    return _vigente(_listas(snapshot), 'precio_lista', sku, dia)[0]


def ritmo(snapshot, sku: str, corte: date) -> dict:
    """Unidades y precio neto del SKU en los últimos 28 días, todas las bodegas."""
    return _ritmo(snapshot, sku, corte)
