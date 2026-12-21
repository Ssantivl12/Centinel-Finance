"""Control de abastecimiento (OPE-POL-007 §2 cobertura y §3 proveedores) y opciones de reposición, sin LLM.

Cobertura oficial: existencia ÷ salidas promedio de 30 días por SKU y bodega, contra el mínimo de su clase
(A 10, B 7, C 5 días; crítico con menos de 5 y pedidos pendientes de despacho). Una orden que no llegó en su
fecha esperada está retrasada. El peligro real se mide proyectando el stock con la demanda del modelo LightGBM
(si hay uno entrenado hasta el corte) contra la próxima llegada confiable: una orden vencida no cuenta como
suministro. Para cada opción de reposición se calcula llegada, historial del proveedor, costo y efecto en el
margen. La probabilidad de éxito y el juicio de peligro los da JEV en el grafo, con esta evidencia.
"""
import math
from datetime import date, timedelta

import pandas as pd

from conocimiento.catalogo import coberturas, margen_minimo, politicas_para
from datos import margen as m
from datos.clientes import evidencia
from inventario.datos import BODEGAS_CIUDAD

VERSION = 'control-abastecimiento-1'
HORIZONTE = 30
DIAS_DEMANDA = 30
CRITICO = 5
DIAS_SERIE = 30


def reglas(corte: date) -> dict | None:
    """Cobertura mínima por clase y extractos de OPE-POL-007 vigentes; None antes de su vigencia."""
    if not politicas_para('inventario', corte):
        return None
    fragmentos = [f for f in politicas_para('inventario', corte) if f.codigo == 'OPE-POL-007']
    critico = [f.metadata['cobertura_menor_dias'] for f in fragmentos if 'cobertura_menor_dias' in f.metadata]
    return {'cobertura': coberturas(corte), 'critico_dias': critico[0] if critico else CRITICO,
            'ids': sorted(f.id for f in fragmentos)}


def episodio(sku: str, bodega: str, desde: date) -> str:
    return f'quiebre:{sku}:{bodega}:{desde}'


def partes(episodio_: str) -> tuple[str, str, date]:
    _, sku, bodega, desde = episodio_.split(':')
    return sku, bodega, date.fromisoformat(desde)



def _corte(datos) -> pd.Timestamp:
    return datos.diario.fecha.max()


def _foto(datos) -> pd.DataFrame:
    """Existencia al corte y salidas promedio de 30 días (definición de v_cobertura_inventario)."""
    corte = _corte(datos)
    d = datos.diario
    hoy = d.loc[d.fecha == corte, ['sku', 'bodega_id', 'existencia_final']].set_index(['sku', 'bodega_id'])
    ultimos = d.loc[(d.fecha > corte-timedelta(days=DIAS_DEMANDA)) & (d.fecha <= corte)]
    hoy['demanda_30d'] = ultimos.groupby(['sku', 'bodega_id']).salidas.mean()
    catalogo = datos.productos.set_index('sku')
    hoy = hoy.reset_index()
    for col in ('clase_abc', 'proveedor_id', 'linea'):
        hoy[col] = hoy.sku.map(catalogo[col]) if col in catalogo else None
    hoy['cobertura_dias'] = (hoy.existencia_final/hoy.demanda_30d).where(hoy.demanda_30d > 0)
    return hoy


def _pendientes_despacho(snapshot) -> dict[tuple[str, str], int]:
    """Unidades de pedidos en estado Pendiente de despacho al corte (estado final del kit)."""
    resultado: dict[tuple[str, str], int] = {}
    for r in snapshot.lineas:
        if r.get('estado') == 'Pendiente de despacho':
            clave = (r['sku'], BODEGAS_CIUDAD.get(r.get('ciudad')))
            resultado[clave] = resultado.get(clave, 0)+int(float(r['cantidad']))
    return resultado


def historial_proveedor(datos, proveedor: str, sku: str | None = None) -> dict:
    """Cumplimiento de entregas al corte: órdenes con fecha esperada ya cumplida y cuántas llegaron a tiempo."""
    corte = _corte(datos)
    oc = datos.ordenes.loc[(datos.ordenes.proveedor_id == proveedor) & (datos.ordenes.fecha_esperada <= corte)]
    recibida = oc.fecha_recibida.notna() & (oc.fecha_recibida <= corte)
    a_tiempo = recibida & (oc.fecha_recibida <= oc.fecha_esperada)
    abiertas = oc.loc[~recibida]
    return {'ordenes_vencidas_al_corte': len(oc), 'entregadas_a_tiempo': int(a_tiempo.sum()),
            'cumplimiento_pct': round(100*float(a_tiempo.mean()), 1) if len(oc) else None,
            'ordenes_retrasadas_abiertas': len(abiertas),
            'ha_suministrado_sku': bool(sku and (datos.ordenes.loc[(datos.ordenes.proveedor_id == proveedor)
                                                                   & (datos.ordenes.fecha_oc <= corte)].sku == sku).any())}


def _plan_ml(datos, modelo, claves: list[tuple[str, str]]) -> tuple[dict, str | None]:
    """Demanda diaria y compra recomendada del primer periodo del plan LightGBM, por SKU y bodega."""
    if modelo is None or not claves:
        return {}, None
    from inventario.planificacion import planificar
    corte = _corte(datos)
    pronostico = modelo.pronosticar(datos, corte, 1)
    indice = pd.MultiIndex.from_frame(pronostico[['sku', 'bodega_id']])
    pronostico = pronostico.loc[indice.isin(claves)]
    if pronostico.empty:
        return {}, None
    plan = planificar(datos, pronostico, modelo.metadata, corte)
    resultado = {}
    for r in plan.resultados:
        mes = r.meses[0]
        dias = (mes.fin-mes.inicio).days+1
        resultado[(r.sku, r.bodega_id)] = {
            'demanda_diaria': mes.demanda_pronosticada/dias, 'demanda_periodo': round(mes.demanda_pronosticada, 1),
            'periodo_inicio': mes.inicio, 'periodo_fin': mes.fin, 'stock_seguridad': mes.stock_seguridad,
            'cantidad_recomendada_a_comprar': mes.cantidad_recomendada_a_comprar,
            'cantidad_total_a_recibir': mes.cantidad_total_a_recibir_recomendada, 'metodo': mes.metodo}
    return resultado, modelo.metadata.get('entrenado_hasta')



def control_abastecimiento(snapshot, datos, modelo=None) -> dict | None:
    """Filas SKU-bodega fuera de lo normal al corte, con su proyección y estado; None antes de la política."""
    corte = _corte(datos).date()
    r = reglas(corte)
    if r is None:
        return None
    foto = _foto(datos)
    foto['minimo'] = foto.clase_abc.map(r['cobertura'])
    pendientes = datos.pendientes(pd.Timestamp(corte))
    vencidas = pendientes.loc[pendientes.retrasada]
    claves_vencidas = set(zip(vencidas.sku, vencidas.bodega_id))
    despacho = _pendientes_despacho(snapshot)
    candidatos = foto.loc[(foto.cobertura_dias < foto.minimo)
                          | [(s, b) in claves_vencidas for s, b in zip(foto.sku, foto.bodega_id)]]
    ml, entrenado = _plan_ml(datos, modelo, list(zip(candidatos.sku, candidatos.bodega_id)))
    filas = []
    for f in candidatos.itertuples():
        clave = (f.sku, f.bodega_id)
        oc = pendientes.loc[(pendientes.sku == f.sku) & (pendientes.bodega_id == f.bodega_id)]
        propias_vencidas = oc.loc[oc.retrasada].sort_values('fecha_esperada')
        futuras = oc.loc[~oc.retrasada].sort_values('fecha_esperada')
        plan = ml.get(clave)
        demanda = plan['demanda_diaria'] if plan else float(f.demanda_30d or 0)
        existencia = float(f.existencia_final)
        dias = existencia/demanda if demanda > 0 else None
        quiebre = corte+timedelta(days=math.floor(dias)) if dias is not None else None
        llegada = futuras.fecha_esperada.iloc[0].date() if len(futuras) else None
        horizonte = corte+timedelta(days=HORIZONTE)
        sin_stock = _dias_sin_stock(quiebre, None, llegada, horizonte)
        pnet = m.ritmo(snapshot, f.sku, corte)['precio_neto_cop']
        costo = m.costo_vigente(snapshot, f.sku, corte)
        unidades = sin_stock*demanda
        pend_despacho = despacho.get(clave, 0)
        cobertura = None if pd.isna(f.cobertura_dias) else round(float(f.cobertura_dias), 1)
        critico = cobertura is not None and cobertura < r['critico_dias'] and pend_despacho > 0
        peligro = quiebre is not None and quiebre <= horizonte and (llegada is None or quiebre < llegada)
        if critico:
            estado = 'critico'
        elif peligro and (len(propias_vencidas) or (cobertura is not None and cobertura < f.minimo)):
            estado = 'en_peligro'
        elif len(propias_vencidas):
            estado = 'oc_retrasada'
        else:
            estado = 'bajo_minimo'
        filas.append({
            'sku': f.sku, 'bodega_id': f.bodega_id, 'linea': f.linea, 'clase_abc': f.clase_abc,
            'proveedor_id': f.proveedor_id, 'existencia': existencia, 'demanda_30d': round(float(f.demanda_30d or 0), 2),
            'cobertura_dias': cobertura, 'cobertura_minima_dias': int(f.minimo),
            'pendientes_despacho_unidades': pend_despacho,
            'demanda_diaria_proyectada': round(demanda, 2),
            'metodo_demanda': 'lightgbm' if plan else 'promedio_salidas_30d',
            'dias_hasta_quiebre': round(dias, 1) if dias is not None else None, 'fecha_quiebre_estimada': quiebre,
            'ocs_vencidas': len(propias_vencidas),
            'oc_vencida': propias_vencidas.oc_id.iloc[0] if len(propias_vencidas) else None,
            'oc_vencida_proveedor': propias_vencidas.proveedor_id.iloc[0] if len(propias_vencidas) else None,
            'oc_vencida_fecha_esperada': propias_vencidas.fecha_esperada.iloc[0].date() if len(propias_vencidas) else None,
            'oc_vencida_unidades': int(propias_vencidas.cantidad_pendiente.sum()),
            'proxima_llegada': llegada, 'proxima_llegada_unidades': int(futuras.cantidad_pendiente.iloc[0]) if len(futuras) else 0,
            'dias_sin_stock_sin_accion': sin_stock,
            'precio_neto_cop': pnet, 'costo_vigente_cop': costo,
            'ventas_en_riesgo_cop': round(unidades*pnet) if pnet else 0,
            'margen_en_riesgo_cop': round(unidades*(pnet-costo)) if pnet and costo else 0,
            'cantidad_recomendada_ml': plan['cantidad_recomendada_a_comprar'] if plan else None,
            'cantidad_total_ml': plan['cantidad_total_a_recibir'] if plan else None,
            'estado': estado})
    orden = {'critico': 0, 'en_peligro': 1, 'oc_retrasada': 2, 'bajo_minimo': 3}
    filas.sort(key=lambda x: (orden[x['estado']], -x['ventas_en_riesgo_cop']))
    return {'fecha_corte': corte, 'politica': r['ids'], 'coberturas': r['cobertura'], 'horizonte_dias': HORIZONTE,
            'modelo_entrenado_hasta': entrenado, 'filas': filas}


def _dias_sin_stock(quiebre: date | None, llegada_opcion: date | None, llegada_actual: date | None, horizonte: date) -> int:
    """Días sin existencias dentro del horizonte entre el quiebre y la primera llegada útil."""
    if quiebre is None or quiebre > horizonte:
        return 0
    fin = min(d for d in (llegada_opcion, llegada_actual, horizonte) if d is not None)
    return max(0, (fin-quiebre).days)



def proveedores_linea(snapshot, datos, fila: dict) -> list[dict]:
    """Proveedor actual y alternos de la misma línea, con lead time, cumplimiento y costo estimado.

    El kit no trae cotizaciones de proveedores alternos: el costo se estima con la relación costo/lista de sus
    otros productos de la línea aplicada a la lista de este SKU. Es un supuesto declarado.
    """
    corte = _corte(datos).date()
    productos = datos.productos
    proveedores = datos.proveedores.set_index('proveedor_id')
    lista = m.lista_vigente(snapshot, fila['sku'], corte)
    candidatos = sorted(set(productos.loc[productos.linea == fila['linea'], 'proveedor_id']))
    filas = []
    for proveedor in candidatos:
        actual = proveedor == fila['proveedor_id']
        if actual:
            costo, base = fila['costo_vigente_cop'], 'costo vigente del SKU'
            rango = (costo, costo)
        else:
            razones = []
            for sku in productos.loc[(productos.linea == fila['linea']) & (productos.proveedor_id == proveedor), 'sku']:
                c, l = m.costo_vigente(snapshot, sku, corte), m.lista_vigente(snapshot, sku, corte)
                if c and l:
                    razones.append(c/l)
            if not razones or not lista:
                continue
            razones = pd.Series(razones)
            costo = round(float(razones.median())*lista)
            rango = (round(float(razones.quantile(.25))*lista), round(float(razones.quantile(.75))*lista))
            base = f'relación costo/lista de {len(razones)} SKU del proveedor en la línea (mediana; rango intercuartil)'
        h = historial_proveedor(datos, proveedor, fila['sku'])
        lead = int(proveedores.loc[proveedor, 'lead_time_dias'])
        filas.append({'proveedor_id': proveedor, 'es_actual': actual, 'pais': proveedores.loc[proveedor].get('pais'),
                      'lead_time_dias': lead, 'llegada_estimada': corte+timedelta(days=lead),
                      **h, 'costo_unitario_cop': costo, 'costo_min_cop': rango[0], 'costo_max_cop': rango[1], 'base_costo': base,
                      'diferencia_costo_pct': round(100*(costo/fila['costo_vigente_cop']-1), 1) if fila['costo_vigente_cop'] else None})
    return filas


def opciones(snapshot, datos, fila: dict, proveedores: list[dict]) -> list[dict]:
    """Expeditar al proveedor actual, cambiar de proveedor o cubrir el hueco con un alterno, con su riesgo-beneficio."""
    corte = _corte(datos).date()
    d = fila['demanda_diaria_proyectada']
    if d <= 0 or not fila['precio_neto_cop'] or not fila['costo_vigente_cop']:
        return []
    actual = next((p for p in proveedores if p['es_actual']), None)
    alternos = [p for p in proveedores if not p['es_actual']]
    minimo = margen_minimo(fila['linea'], corte)
    pnet, costo = fila['precio_neto_cop'], fila['costo_vigente_cop']
    quiebre = fila['fecha_quiebre_estimada']
    horizonte = corte+timedelta(days=HORIZONTE)
    lead_actual = actual['lead_time_dias'] if actual else 0
    puente = math.ceil(d*(lead_actual+fila['cobertura_minima_dias']))
    plan = max(fila['oc_vencida_unidades'], fila['cantidad_total_ml'] or 0, puente)

    def opcion(tipo, p, cantidad, descripcion):
        sin_stock = _dias_sin_stock(quiebre, p['llegada_estimada'], fila['proxima_llegada'], horizonte)
        protegidos = (fila['dias_sin_stock_sin_accion']-sin_stock)*d
        diferencia = cantidad*(p['costo_unitario_cop']-costo)
        peor = cantidad*(p['costo_max_cop']-costo)
        margen_pct = round(100*(1-p['costo_unitario_cop']/pnet), 1)
        protegido = round(protegidos*(pnet-costo))
        return {'opcion': tipo, 'proveedor_id': p['proveedor_id'], 'descripcion': descripcion, 'cantidad': int(cantidad),
                'llegada_estimada': p['llegada_estimada'],
                'llega_antes_del_quiebre': quiebre is None or p['llegada_estimada'] <= quiebre,
                'dias_sin_stock_con_opcion': sin_stock, 'dias_sin_stock_sin_accion': fila['dias_sin_stock_sin_accion'],
                'unidades_protegidas': round(protegidos, 1), 'ventas_protegidas_cop': round(protegidos*pnet),
                'margen_protegido_cop': protegido, 'costo_unitario_cop': p['costo_unitario_cop'],
                'diferencia_costo_total_cop': round(diferencia), 'diferencia_costo_peor_caso_cop': round(peor),
                'margen_unitario_pct': margen_pct, 'margen_unitario_actual_pct': round(100*(1-costo/pnet), 1),
                'margen_minimo_pct': minimo, 'cumple_margen_minimo': margen_pct >= minimo,
                'beneficio_neto_cop': round(protegido-diferencia), 'beneficio_neto_peor_caso_cop': round(protegido-peor),
                'cumplimiento_pct': p['cumplimiento_pct'],
                'ordenes_retrasadas_abiertas': p['ordenes_retrasadas_abiertas'],
                'ha_suministrado_sku': p['ha_suministrado_sku'], 'lead_time_dias': p['lead_time_dias'],
                'base_costo': p['base_costo']}

    resultado = []
    if actual:
        resultado.append(opcion('expeditar_proveedor_actual', actual, puente,
                                f"Pedir a {actual['proveedor_id']} una entrega urgente de {puente} unidades y confirmar la orden vencida"))
    if alternos:
        evaluados = [(opcion('cambiar_proveedor', p, plan, ''), p) for p in alternos]
        _, mejor = max(evaluados, key=lambda x: (x[0]['llega_antes_del_quiebre'], -x[0]['dias_sin_stock_con_opcion'],
                                                 x[0]['beneficio_neto_cop'], (x[1]['cumplimiento_pct'] or 0)))
        resultado.append(opcion('cambiar_proveedor', mejor, plan,
                                f"Comprar {plan} unidades a {mejor['proveedor_id']} en reemplazo del abastecimiento de {fila['proveedor_id']}"))
        resultado.append(opcion('puente_proveedor_alterno', mejor, puente,
                                f"Cubrir el hueco con {puente} unidades de {mejor['proveedor_id']} y mantener la orden de {fila['proveedor_id']}"))
    return resultado


def salvable(fila: dict, opciones_: list[dict]) -> str:
    if not opciones_ or fila['dias_sin_stock_sin_accion'] == 0:
        return 'sin_quiebre_proyectado'
    if any(o['llega_antes_del_quiebre'] for o in opciones_):
        return 'salvable'
    if any(o['dias_sin_stock_con_opcion'] < fila['dias_sin_stock_sin_accion'] for o in opciones_):
        return 'parcialmente_salvable'
    return 'no_salvable'



def evidencia_sku(snapshot, datos, modelo, sku: str, bodega: str, control: dict | None = None) -> list:
    control = control or control_abastecimiento(snapshot, datos, modelo)
    if control is None:
        raise ValueError('OPE-POL-007 no estaba vigente al corte')
    fila = next((f for f in control['filas'] if f['sku'] == sku and f['bodega_id'] == bodega), None)
    if fila is None:
        raise ValueError(f'{sku} en {bodega} ya no está bajo el mínimo ni tiene órdenes vencidas al corte')
    corte = control['fecha_corte']
    proveedores = proveedores_linea(snapshot, datos, fila)
    opciones_ = opciones(snapshot, datos, fila, proveedores)
    parametros = {'sku': sku, 'bodega_id': bodega, 'data_version': snapshot.version, 'formula_version': VERSION,
                  'modelo_entrenado_hasta': str(control['modelo_entrenado_hasta'])}
    resumen = {**fila, 'salvable': salvable(fila, opciones_), 'horizonte_dias': HORIZONTE,
               'modelo_entrenado_hasta': control['modelo_entrenado_hasta']}
    t = datos.ordenes
    ordenes = t.loc[(t.sku == sku) & (t.bodega_id == bodega) & (t.fecha_oc <= pd.Timestamp(corte))].sort_values('fecha_oc').tail(8)
    filas_oc = [{'oc_id': o.oc_id, 'proveedor_id': o.proveedor_id, 'fecha_oc': o.fecha_oc.date(),
                 'fecha_esperada': o.fecha_esperada.date(), 'cantidad': int(o.cantidad),
                 'recibida_al_corte': bool(pd.notna(o.fecha_recibida) and o.fecha_recibida <= pd.Timestamp(corte)),
                 'dias_vencida': max(0, (pd.Timestamp(corte)-o.fecha_esperada).days)
                     if not (pd.notna(o.fecha_recibida) and o.fecha_recibida <= pd.Timestamp(corte)) else 0}
                for o in ordenes.itertuples()]
    d = datos.diario
    serie = d.loc[(d.sku == sku) & (d.bodega_id == bodega) & (d.fecha > pd.Timestamp(corte)-timedelta(days=DIAS_SERIE))]
    filas_serie = [{'fecha': x.fecha.date(), 'existencia_final': float(x.existencia_final), 'salidas': float(x.salidas),
                    'entradas': float(x.entradas)} for x in serie.itertuples()]
    return [evidencia('abastecimiento_sku', corte, [resumen], parametros),
            evidencia('serie_stock_sku', corte, filas_serie, parametros),
            evidencia('ordenes_compra_sku', corte, filas_oc, parametros),
            evidencia('proveedores_alternos', corte, proveedores, parametros),
            evidencia('opciones_abastecimiento', corte, opciones_, parametros)]
