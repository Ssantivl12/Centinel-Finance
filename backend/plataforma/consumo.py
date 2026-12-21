"""Agrega solo eventos de consumo por respuesta; las trazas del grafo no se vuelven a sumar."""
from contratos.consumo import ConsumoIA, ConsumoModelo, ConsumoProveedor


def resumir(eventos, *, persistente: bool) -> ConsumoIA:
    grupos = {}
    fechas = []
    for evento in eventos:
        if evento.tipo != 'consumo_ia':
            continue
        d = evento.datos
        clave = (d['proveedor'], d['modelo'])
        grupo = grupos.setdefault(clave, ConsumoModelo(proveedor=clave[0], modelo=clave[1]))
        grupo.llamadas += 1
        grupo.tokens_entrada += d['tokens_entrada']
        grupo.tokens_salida += d['tokens_salida']
        if d.get('costo_usd') is None:
            grupo.llamadas_sin_tarifa += 1
        else:
            grupo.costo_usd += d['costo_usd']
        fechas.append(evento.en)
    proveedores = []
    for nombre in ('claude', 'jev', 'openai'):
        modelos = sorted((m for m in grupos.values() if m.proveedor == nombre), key=lambda m: m.modelo)
        for m in modelos:
            m.costo_usd = round(m.costo_usd, 9)
        proveedores.append(ConsumoProveedor(proveedor=nombre, modelos=modelos,
            llamadas=sum(m.llamadas for m in modelos), tokens_entrada=sum(m.tokens_entrada for m in modelos),
            tokens_salida=sum(m.tokens_salida for m in modelos),
            costo_usd=round(sum(m.costo_usd for m in modelos), 9),
            llamadas_sin_tarifa=sum(m.llamadas_sin_tarifa for m in modelos)))
    return ConsumoIA(proveedores=proveedores, llamadas=sum(p.llamadas for p in proveedores),
        tokens=sum(p.tokens_entrada + p.tokens_salida for p in proveedores),
        costo_usd=round(sum(p.costo_usd for p in proveedores), 9),
        llamadas_sin_tarifa=sum(p.llamadas_sin_tarifa for p in proveedores),
        desde=min(fechas) if fechas else None, hasta=max(fechas) if fechas else None, persistente=persistente,
        alcance='Respuestas con uso informado desde la activación del registro, incluidos chat, informes y agentes. '
                'Las ejecuciones anteriores y los fallos sin datos de uso no se pueden reconstruir. '
                'Importes estimados con las tarifas configuradas del backend, no una factura del proveedor. '
                'Las fechas corresponden al momento de cada llamada, no a la fecha de corte de los datos.')
