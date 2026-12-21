"""Cartera y pagos al corte, compartidos por CSV, PostgreSQL, Vigía y agentes."""
from collections import defaultdict
from decimal import Decimal

from datos.clientes import decimal, evidencia, fecha


def cartera_total(s):
    if ('cartera_total', '') in s.cache:
        return s.cache['cartera_total', '']
    pagado = defaultdict(Decimal)
    por_factura = defaultdict(list)
    for p in s.pagos:
        pagado[p['factura_id']] += decimal(p['valor'])
        por_factura[p['factura_id']].append(p)
    filas = {}
    for cid, c in s.clientes.items():
        filas[cid] = dict(cliente_id=cid, segmento=c['segmento'], plazo_dias=int(c['plazo_dias']),
            cupo_cop=decimal(c['cupo_credito']), saldo_abierto_cop=Decimal(0),
            saldo_vencido_cop=Decimal(0), max_dias_vencido=0, ultima_factura=None,
            tramos=defaultdict(lambda: {'facturas': 0, 'saldo_cop': Decimal(0)}), meses=defaultdict(list))
    for f in s.facturas:
        cid = f['cliente_id']
        if cid not in filas:
            continue
        r = filas[cid]; ff = fecha(f['fecha_factura'])
        r['ultima_factura'] = max(r['ultima_factura'] or ff, ff)
        saldo = max(Decimal(0), decimal(f['valor_total'])-pagado[f['factura_id']])
        dias = (s.corte-fecha(f['fecha_vencimiento'])).days
        if saldo:
            tramo = 'al_dia' if dias <= 0 else '1_15' if dias <= 15 else '16_30' if dias <= 30 else '31_60' if dias <= 60 else 'mas_60'
            r['tramos'][tramo]['saldo_cop'] += saldo
            r['tramos'][tramo]['facturas'] += 1
            r['saldo_abierto_cop'] += saldo
            if dias > 0:
                r['saldo_vencido_cop'] += saldo
                r['max_dias_vencido'] = max(r['max_dias_vencido'], dias)
        pagos = por_factura[f['factura_id']]
        if not saldo and pagos:
            diario = defaultdict(Decimal)
            for pago in pagos:
                diario[fecha(pago['fecha_pago'])] += decimal(pago['valor'])
            acumulado, liquidacion = Decimal(0), None
            for dia, importe in sorted(diario.items()):
                if acumulado < decimal(f['valor_total']) <= acumulado + importe:
                    liquidacion = dia
                acumulado += importe
            if liquidacion:
                r['meses'][ff.strftime('%Y-%m')].append((liquidacion-ff).days)
    total = sum(r['saldo_vencido_cop'] for r in filas.values())
    for r in filas.values():
        r['pct_vencido_total'] = round(100*float(r['saldo_vencido_cop']/total), 1) if total else 0
    s.cache['cartera_total', ''] = filas
    return filas


def metricas(s, cid):
    r = cartera_total(s)[cid]
    meses = sorted(m for m in r['meses'] if m < s.corte.strftime('%Y-%m'))
    reciente = meses[-1] if meses else None
    base = [d for m in meses[:-1] for d in r['meses'][m]]
    actual = r['meses'][reciente] if reciente else []
    promedio = sum(base)/len(base) if base else None
    promedio_actual = sum(actual)/len(actual) if actual else None
    aumento = (promedio_actual/promedio-1)*100 if promedio and promedio_actual is not None else None
    return {k: v for k, v in r.items() if k not in ('tramos', 'meses')} | {
        'mes_reciente': reciente, 'meses_base': ', '.join(meses[:-1]),
        'pagos_base': len(base), 'pagos_recientes': len(actual),
        'dias_pago_base': promedio, 'dias_pago_reciente': promedio_actual,
        'aumento_pct': aumento, 'historia_suficiente': aumento is not None,
        'alerta_vencimiento': r['max_dias_vencido'] > 15,
        'alerta_cupo': r['saldo_abierto_cop'] > r['cupo_cop'],
        'alerta_deterioro': aumento is not None and aumento > 50,
        'formula': 'Media por factura liquidada, agrupada por mes de factura; último mes cerrado observado / media de pagos de meses anteriores - 1.',
        'limitacion': 'Pagos observados al corte: los impagos no entran al promedio. Los abonos reducen el saldo sin cerrar la factura. cupo es foto final.'}


def consultas(s, alerta):
    cid = alerta.entidad.entidad_id
    r = cartera_total(s)[cid]
    parametros = {'cliente_id': cid}
    tendencias = [{'mes': m, 'dias_pago_prom': round(sum(ds)/len(ds), 1), 'facturas_pagadas': len(ds)}
                  for m, ds in sorted(r['meses'].items())]
    tramos = [{'tramo': t, **v} for t, v in sorted(r['tramos'].items())]
    exposicion = {k: v for k, v in r.items() if k not in ('tramos', 'meses')}
    return [evidencia(n, s.corte, fs, parametros) for n, fs in [
        ('tendencia_dias_pago', tendencias), ('antiguedad_cartera', tramos),
        ('exposicion_cliente', [exposicion]), ('regla_mora', [metricas(s, cid)])]]
