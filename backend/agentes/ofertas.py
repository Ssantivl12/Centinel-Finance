"""Oferta a precios vigentes con cantidades explícitas; no estima conversión ni demanda."""
from datos.clientes import evidencia, decimal, TOPES
from agentes.retencion import validar_oferta


def simular(snapshot,cid,solicitud):
    if snapshot.corte.isoformat()<'2026-01-01':
        raise ValueError('Las políticas comerciales aún no están vigentes')
    if len({l.sku for l in solicitud.lineas})!=len(solicitud.lineas):
        raise ValueError('Agrupe las cantidades de cada SKU en una sola línea')
    productos={p['sku']:p for p in snapshot.productos(cid)}
    cartera=snapshot.cartera(cid)
    autoridades={a.autoridad for a in solicitud.autorizaciones}
    filas=[]
    for linea in solicitud.lineas:
        p=productos.get(linea.sku)
        if not p or p['precio_actual'] is None or p['costo_actual'] is None:
            raise ValueError('Se requiere producto habitual con precio, costo y disponibilidad al corte')
        valores=validar_oferta(segmento=cartera['segmento'],linea=p['linea'],cantidad=linea.cantidad,
            precio=p['precio_actual'],costo=p['costo_actual'],descuento=linea.descuento_pct,existencia=p['existencia'],
            dias_mora=cartera['max_dias_vencido'],contado=solicitud.contado,
            aprobacion_especial='gerencia_comercial' in autoridades)
        filas.append({'cliente_id':cid,'sku':linea.sku,'cantidad':linea.cantidad,
            'precio_lista_cop':p['precio_actual'],'costo_unitario_cop':p['costo_actual'],
            'descuento_pct':linea.descuento_pct,**valores})
    venta=sum(f['venta_neta_cop'] for f in filas)
    total=round(decimal(venta)*decimal('1.19'))
    if not solicitud.contado and decimal(cartera['saldo_abierto_cop'])+total>decimal(cartera['cupo_cop']):
        if 'direccion_financiera' not in autoridades:
            raise ValueError('El pedido excede el cupo: requiere autorización de Dirección Financiera')
    q=evidencia('oferta_retencion',snapshot.corte,filas,{'cliente_id':cid,'contado':solicitud.contado,
        'autorizaciones':[a.model_dump() for a in solicitud.autorizaciones],
        'formula':'Neto=cantidad*lista*(1-descuento/100); margen=neto-costo; total=neto*1.19'})
    return q,{'lineas':filas,'venta_neta_cop':venta,'total_con_iva_cop':total,
        'margen_cop':sum(f['margen_cop'] for f in filas),'beneficio_recuperacion_cop':None,
        'contado':solicitud.contado,'autorizaciones':[a.model_dump() for a in solicitud.autorizaciones],
        'query_id':q.query_id,'data_version':snapshot.version}
