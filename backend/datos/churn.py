"""Señales exploratorias de churn, sin modelos de probabilidad ni atribución causal.

Las ventanas equilibran días de semana; no constituyen un ajuste estacional anual.
Los umbrales están documentados en docs/modulos/churn/datos-y-reglas.md.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from datos.clientes import decimal, fecha

DIAS = 28
MIN_PEDIDOS = 5
ETIQUETAS = {'actividad_residual': 'actividad residual', 'caida_ventas': 'ventas en descenso',
             'caida_frecuencia': 'compras menos frecuentes', 'ticket_gradual': 'ticket en descenso gradual',
             'concentracion_linea': 'compras concentradas en una línea',
             'canasta_menor_precio': 'canasta de menor precio de referencia'}
LIMITES = ('Umbrales exploratorios no calibrados. Un ciclo anual no confirma estacionalidad. '
           'Segmento, ciudad, proveedor y cancelaciones son atributos sin versiones históricas. '
           'No hay motivos de baja, CRM ni resultados causales de intervenciones.')


def ventanas(s, cid):
    resultado = []
    for i in (2, 1, 0):
        fin = s.corte - timedelta(days=DIAS*i)
        inicio = fin - timedelta(days=DIAS-1)
        pedidos = [p for p in s.por_cliente[cid] if inicio <= fecha(p['fecha']) <= fin]
        ids = {p['pedido_id'] for p in pedidos}
        ls = [r for r in s.lineas_cliente[cid] if r['pedido_id'] in ids]
        ventas = sum((decimal(r['valor_neto']) for r in ls), Decimal(0))
        margen = sum((decimal(r['valor_neto'])-decimal(r['cantidad'])*decimal(r['costo_unitario'])
                      for r in ls), Decimal(0))
        completa = max(s.inicio, fecha(s.clientes[cid]['fecha_alta'])) <= inicio
        resultado.append({'inicio': inicio, 'fin': fin, 'pedidos': len(ids),
            'ventas_cop': round(ventas), 'margen_cop': round(margen),
            'ticket_cop': float(ventas/len(ids)) if ids else None,
            'lineas_distintas': len({r['linea'] for r in ls}),
            'skus_distintos': len({r['sku'] for r in ls}),
            'ventana_completa': completa,
            'detalle_completo': ids == {r['pedido_id'] for r in ls}})
    return resultado


def _ratio(actual, base):
    return round(float(actual/base), 4) if base and actual is not None else None


def perfil(s, cid):
    key = ('perfil_churn', cid)
    if key in s.cache:
        return s.cache[key]
    vs = ventanas(s, cid)
    antigua, media, reciente = vs
    suficiente = (all(v['ventana_completa'] and v['detalle_completo'] for v in vs)
                  and min(antigua['pedidos'], media['pedidos']) >= MIN_PEDIDOS
                  and s.actividad(cid)['historial_suficiente'])
    base = (antigua['ventas_cop']+media['ventas_cop'])/2
    pedidos_base = (antigua['pedidos']+media['pedidos'])/2
    senales = []
    if suficiente:
        if reciente['pedidos'] > 0 and base > 0 and 0 < reciente['ventas_cop'] <= base*.25:
            senales.append('actividad_residual')
        for campo, codigo, factor in [('ventas_cop', 'caida_ventas', .8),
                                       ('pedidos', 'caida_frecuencia', .8),
                                       ('ticket_cop', 'ticket_gradual', .85)]:
            valores = [v[campo] for v in vs]
            if (all(x is not None and x > 0 for x in valores)
                    and (campo != 'ticket_cop' or reciente['pedidos'] >= MIN_PEDIDOS)
                    and valores[1] <= valores[0]*factor and valores[2] <= valores[1]*factor):
                senales.append(codigo)
        if (reciente['pedidos'] >= MIN_PEDIDOS and reciente['lineas_distintas'] == 1
                and min(antigua['lineas_distintas'], media['lineas_distintas']) >= 3):
            senales.append('concentracion_linea')
    r = {'cliente_id': cid, 'historial_comparable': suficiente,
         'senales': ', '.join(senales), 'numero_senales': len(senales),
         'ventas_base_28d_cop': round(base), 'ventas_recientes_cop': reciente['ventas_cop'],
         'razon_ventas': _ratio(reciente['ventas_cop'], base),
         'razon_pedidos': _ratio(reciente['pedidos'], pedidos_base),
         'continuidad_comercial': bool(suficiente and base > 0
             and reciente['ventas_cop'] >= base*.8 and reciente['pedidos'] >= pedidos_base*.8),
         'causa': 'desconocida', 'limitaciones': LIMITES}
    s.cache[key] = r
    return r


def mezcla(s, cid):
    """Participación por ventas y migración por pedidos; no confundir con fuga total."""
    desde = s.corte-timedelta(days=83)
    frontera = s.corte-timedelta(days=28)
    base = [r for r in s.lineas_cliente[cid] if desde <= fecha(r['fecha']) <= frontera]
    actual = [r for r in s.lineas_cliente[cid] if fecha(r['fecha']) > frontera]
    salida = []
    for dim in ('linea', 'proveedor_id', 'canal', 'vendedor_id'):
        grupos = [defaultdict(float), defaultdict(float)]
        listas = [base, actual]
        if dim in ('canal', 'vendedor_id'):
            listas = [[p for p in s.por_cliente[cid] if desde <= fecha(p['fecha']) <= frontera],
                      [p for p in s.por_cliente[cid] if fecha(p['fecha']) > frontera]]
        for acumulado, filas in zip(grupos, listas):
            for r in filas:
                acumulado[r.get(dim) or 'sin_dato'] += (1 if dim in ('canal', 'vendedor_id')
                                                       else float(r['valor_neto']))
        totales = [sum(g.values()) for g in grupos]
        dominantes = [max(g, key=g.get) if g else None for g in grupos]
        cambio = (None not in dominantes and 'sin_dato' not in dominantes
                  and dominantes[0] != dominantes[1]
                  and all(g[d]/t >= .6 for g, d, t in zip(grupos, dominantes, totales)))
        for valor in sorted(set(grupos[0]) | set(grupos[1])):
            shares = [100*g[valor]/t if t else None for g, t in zip(grupos, totales)]
            salida.append({'dimension': dim, 'valor': valor,
                'participacion_base_pct': round(shares[0], 2) if shares[0] is not None else None,
                'participacion_reciente_pct': round(shares[1], 2) if shares[1] is not None else None,
                'desaparece': grupos[0][valor] > 0 and grupos[1][valor] == 0,
                'cambio_dominante': bool(cambio),
                'interpretacion': ('Migración interna con continuidad comercial; no demuestra fuga.'
                    if cambio and dim in ('canal', 'vendedor_id') and perfil(s, cid)['continuidad_comercial']
                    else 'Cambio de composición; investigar necesidades, precio y disponibilidad.')})
    return salida


def precios(s, cid):
    desde = s.corte-timedelta(days=83)
    frontera = s.corte-timedelta(days=28)
    grupos = [defaultdict(lambda: [Decimal(0), Decimal(0)]) for _ in range(2)]
    for r in s.lineas_cliente[cid]:
        if fecha(r['fecha']) < desde:
            continue
        g = grupos[int(fecha(r['fecha']) > frontera)][r['sku']]
        g[0] += decimal(r['cantidad']); g[1] += decimal(r['valor_neto'])
    comunes = {k for k in grupos[0].keys() & grupos[1].keys()
               if grupos[0][k][0] > 0 and grupos[1][k][0] > 0}
    totales = [sum((v[1] for v in g.values()), Decimal(0)) for g in grupos]
    coberturas = [sum((g[k][1] for k in comunes), Decimal(0))/t if t > 0 else Decimal(0)
                  for g, t in zip(grupos, totales)]
    referencia = {k: grupos[0][k][1]/grupos[0][k][0] for k in comunes}
    promedios = [sum((g[k][0]*referencia[k] for k in comunes), Decimal(0)) /
                sum(g[k][0] for k in comunes) if comunes else None for g in grupos]
    canasta = _ratio(promedios[1], promedios[0])
    costo_base = sum((grupos[1][k][0]*referencia[k] for k in comunes), Decimal(0))
    pagado = sum((grupos[1][k][1] for k in comunes), Decimal(0))
    suficiente = (perfil(s, cid)['historial_comparable'] and ventanas(s, cid)[-1]['pedidos'] >= MIN_PEDIDOS
                  and min(coberturas) >= Decimal('.8'))
    return {'cliente_id': cid, 'sku_comunes': len(comunes),
            'cobertura_base_pct': round(float(coberturas[0]*100), 2),
            'cobertura_reciente_pct': round(float(coberturas[1]*100), 2),
            'indice_composicion': canasta, 'indice_precio_pagado': _ratio(pagado, costo_base),
            'canasta_menor_precio': bool(suficiente and canasta is not None and canasta <= .8),
            'limitacion': 'Proxy de canasta por cantidades de SKU comunes; tamaños/unidades heterogéneos, '
                          'sin catálogo de gamas. No demuestra preferencia por menor calidad.'}


def senales(s, cid):
    r = dict(perfil(s, cid))
    if precios(s, cid)['canasta_menor_precio']:
        r['senales'] = ', '.join(filter(None, [r['senales'], 'canasta_menor_precio']))
        r['numero_senales'] += 1
    return r


def mora_previa(s, cid):
    inicio = s.corte-timedelta(days=28)
    salida = []
    for corte in (inicio, s.corte):
        pagos = defaultdict(Decimal)
        for p in s.pagos:
            if fecha(p['fecha_pago']) <= corte:
                pagos[p['factura_id']] += decimal(p['valor'])
        vencidas = [(f, max(Decimal(0), decimal(f['valor_total'])-pagos[f['factura_id']]))
                    for f in s.facturas if f['cliente_id'] == cid
                    and fecha(f['fecha_factura']) <= corte and fecha(f['fecha_vencimiento']) < corte]
        saldo = sum((v for _, v in vencidas), Decimal(0))
        salida.append({'fecha': corte, 'saldo_vencido_cop': round(saldo),
            'max_dias_vencido': max(((corte-fecha(f['fecha_vencimiento'])).days
                                    for f, v in vencidas if v > 0), default=0),
            'interpretacion': 'Vencido anterior a la ventana reciente; no demuestra causa ni inicio del deterioro.'
                if corte == inicio and saldo > 0 else 'Saldo reconstruido con pagos disponibles a esa fecha.'})
    return salida


def _riesgo(s, cid):
    a = s.actividad(cid)
    return bool((a['historial_suficiente'] and a['veces_intervalo'] is not None
                 and a['veces_intervalo'] > 3 and a['cv'] is not None and a['cv'] < .5)
                or senales(s, cid)['numero_senales'])


def cohortes(s):
    """Mismos miembros en ambos cortes; exposición definida antes de medir deterioro."""
    key = ('cohortes_churn', '')
    if key in s.cache:
        return s.cache[key]
    from datos.clientes import Snapshot
    previo = Snapshot(s.corte-timedelta(days=28), s.pedidos, s.lineas, list(s.clientes.values()))
    fin = s.corte-timedelta(days=56); inicio = fin-timedelta(days=55)
    miembros = defaultdict(set)
    elegibles = {cid for cid in previo.clientes if perfil(previo, cid)['historial_comparable']}
    for cid in sorted(elegibles):
        ps = [p for p in s.por_cliente[cid] if inicio <= fecha(p['fecha']) <= fin]
        if not ps:
            continue
        for dim in ('segmento', 'ciudad'):
            if valor := s.clientes[cid].get(dim): miembros[dim, valor].add(cid)
        for p in ps:
            for dim in ('canal', 'vendedor_id'):
                if valor := p.get(dim): miembros[dim, valor].add(cid)
        for r in s.lineas_cliente[cid]:
            if inicio <= fecha(r['fecha']) <= fin:
                for dim in ('proveedor_id', 'linea'):
                    if valor := r.get(dim): miembros[dim, valor].add(cid)
    riesgos = {cid for cid in elegibles if _riesgo(s, cid)}
    anteriores = {cid for cid in elegibles if _riesgo(previo, cid)}
    salida = []
    for (dim, valor), ids in sorted(miembros.items()):
        n = len(ids)
        if n < 10:
            continue
        afectados = ids & riesgos; antes = ids & anteriores
        tasa = len(afectados)/n; anterior = len(antes)/n
        if len(afectados) < 3 or tasa < .3 or tasa-anterior < .15-1e-9:
            continue
        resto = elegibles-ids
        tasa_resto = len(resto & riesgos)/len(resto) if resto else None
        salida.append({'dimension': dim, 'valor': valor, 'clientes_evaluables': n,
            'afectados': len(afectados), 'afectados_anteriores': len(antes),
            'tasa_pct': round(tasa*100, 2), 'tasa_anterior_pct': round(anterior*100, 2),
            'aumento_pp': round((tasa-anterior)*100, 2),
            'tasa_resto_pct': round(tasa_resto*100, 2) if tasa_resto is not None else None,
            'clientes_afectados': ', '.join(sorted(afectados)),
            'causa': 'desconocida',
            'siguiente_paso': 'Investigar cronología, clientes afectados y no afectados, precios, suministro y atención; '
                'registrar motivo y seguir si el patrón persiste o se extiende.',
            'limitacion': 'Cohortes superpuestas, sin prueba causal ni corrección por múltiples comparaciones. '
                'Coincidencia en ventana común, no bajas confirmadas simultáneas. '+LIMITES})
    s.cache[key] = salida
    return salida
