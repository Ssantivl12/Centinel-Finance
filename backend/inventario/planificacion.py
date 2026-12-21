"""Compras determinísticas después del forecasting. No evalúa proveedores ni emite órdenes."""
import math

import pandas as pd

from contratos.inventario import MesInventario, PlanInventario, PlanSkuBodega, ReajusteOrden
from inventario.features import al_corte
from conocimiento.catalogo import coberturas


def reajustar(orden, cantidad, motivo):
    actual = int(orden.cantidad_pendiente)
    diferencia = cantidad - actual
    accion = 'mantener' if diferencia == 0 else 'cancelar' if cantidad == 0 else 'aumentar' if diferencia > 0 else 'reducir'
    return ReajusteOrden(oc_id=orden.oc_id, sku=orden.sku, bodega_id=orden.bodega_id,
        proveedor_id=orden.proveedor_id, fecha_esperada=orden.fecha_esperada.date(),
        accion=accion, cantidad_actual=actual, cantidad_recomendada=cantidad,
        diferencia_unidades=diferencia, motivo=motivo)


def planificar(datos, pronostico, metadata, corte, *, dias_adicionales=None):
    """dias_adicionales: extensión posterior por (SKU,bodega); nunca modifica features/modelo.

    Se conservan primero las OC de llegada más próxima; el excedente se recorta de las
    últimas. Una necesidad extra aumenta la última OC del periodo, o propone una nueva.
    Cantidad_recomendada_a_comprar es el incremento, NO el total de OC tras reajustes.
    """
    corte = pd.Timestamp(corte)
    cobertura = coberturas(corte.date())
    dias_adicionales = dias_adicionales or {}
    if any(not isinstance(v, int) or not 0 <= v <= 365 for v in dias_adicionales.values()):
        raise ValueError('Días adicionales de seguridad inválidos')
    if pronostico.empty or not pronostico.origen.eq(corte).all():
        raise ValueError('El pronóstico no corresponde al corte de planificación')
    if not pronostico.demanda_pronosticada.map(lambda x: math.isfinite(x) and x >= 0).all():
        raise ValueError('Demanda pronosticada inválida')
    if pronostico.duplicated(['sku', 'bodega_id', 'inicio']).any():
        raise ValueError('Periodo duplicado en pronóstico')
    actuales = datos.diario.loc[datos.diario.fecha == corte].set_index(['sku', 'bodega_id'])
    if actuales.empty:
        raise ValueError('Se requiere inventario exacto al corte; no se arrastra una foto obsoleta')
    pendientes = datos.pendientes(corte)
    catalogo = datos.productos.set_index('sku')
    abc_historica = al_corte(datos.diario, corte).set_index(['sku', 'bodega_id']).clase_abc_historica
    resultados = []
    for (sku, bodega), grupo in pronostico.groupby(['sku', 'bodega_id'], sort=True):
        grupo = grupo.sort_values('inicio')
        if (sku, bodega) not in actuales.index:
            raise ValueError(f'Sin inventario actual para {sku}/{bodega}')
        actual = float(actuales.loc[(sku, bodega), 'existencia_final'])
        clase = str(catalogo.loc[sku, 'clase_abc']) if corte >= datos.fecha_catalogo else abc_historica.loc[(sku, bodega)]
        fuente_abc = 'catalogo_vigente' if corte >= datos.fecha_catalogo else 'ventas_90d_al_corte'
        oc = pendientes.loc[(pendientes.sku == sku) & (pendientes.bodega_id == bodega)]
        saldo = actual
        meses = []
        for fila in grupo.itertuples():
            entrada, fin = fila.inicio, fila.fin
            del_mes = oc.loc[oc.fecha_esperada.between(entrada, fin)].sort_values(['fecha_esperada', 'oc_id'])
            dias = (fin - entrada).days + 1
            demanda = float(fila.demanda_pronosticada)
            demanda_unidades = math.ceil(demanda)
            seguridad_dias = cobertura[clase] + dias_adicionales.get((sku, bodega), 0)
            seguridad = math.ceil(demanda / dias * seguridad_dias)
            pendiente = int(del_mes.cantidad_pendiente.sum())
            neta = demanda + seguridad - saldo - pendiente
            necesidad_total = max(0, math.ceil(demanda_unidades + seguridad - saldo))
            adicional = max(0, necesidad_total - pendiente)
            restante = necesidad_total
            ajustes = []
            ordenes = list(del_mes.itertuples())
            for i, orden in enumerate(ordenes):
                asignada = min(int(orden.cantidad_pendiente), restante)
                if i == len(ordenes) - 1:
                    asignada = restante
                restante -= asignada
                ajustes.append(reajustar(orden, asignada,
                    f'Necesidad del periodo: {necesidad_total} unidades; asignación por fecha esperada y oc_id.'))
            nueva = restante if not ordenes else 0
            advertencias = []
            if (oc.retrasada).any():
                advertencias.append('Órdenes vencidas excluidas de suministro disponible: confirmar llegada antes de comprar duplicado.')
            primera_llegada = del_mes.fecha_esperada.min() if not del_mes.empty else fin
            if demanda and saldo < demanda / dias * (primera_llegada - entrada).days:
                advertencias.append('Posible quiebre antes de la primera llegada: adelantar/confirmar entrega. El balance mensual no asegura disponibilidad diaria.')
            if nueva:
                advertencias.append('La nueva orden requiere acordar una fecha de entrega dentro del periodo.')
            final = max(0., saldo + necesidad_total - demanda_unidades)
            meses.append(MesInventario(mes=entrada.strftime('%Y-%m'), inicio=entrada.date(), fin=fin.date(),
                periodo_parcial=entrada.day != 1, demanda_pronosticada=round(demanda, 6),
                demanda_planificada_unidades=demanda_unidades, metodo=fila.metodo,
                inventario_actual=actual, inventario_inicial_proyectado=saldo,
                ordenes_pendientes=pendiente, dias_stock_seguridad=seguridad_dias,
                stock_seguridad=seguridad, necesidad_neta_unidades=neta,
                cantidad_recomendada_a_comprar=adicional, cantidad_orden_nueva=nueva,
                cantidad_total_a_recibir_recomendada=necesidad_total,
                inventario_final_proyectado=final, reajustes_ordenes=ajustes, advertencias=advertencias))
            saldo = final
        fuera = oc.loc[(oc.fecha_esperada <= corte) | (oc.fecha_esperada > grupo.fin.max())]
        resultados.append(PlanSkuBodega(sku=sku, bodega_id=bodega, clase_abc=clase, fuente_clase_abc=fuente_abc,
            inventario_actual=actual, ordenes_pendientes_total=int(oc.cantidad_pendiente.sum()),
            ordenes_retrasadas_unidades=int(oc.loc[oc.retrasada, 'cantidad_pendiente'].sum()), meses=meses,
            ordenes_fuera_plan=[reajustar(o, int(o.cantidad_pendiente),
                'Confirmar llegada: orden vencida; no se descuenta del suministro.' if o.retrasada
                else 'Entrega posterior al horizonte: conservar hasta ampliar el plan.') for o in fuera.itertuples()]))
    proveedores_ids = set(oc.proveedor_id for oc in pendientes.itertuples()) | set(datos.productos.proveedor_id)
    contexto = datos.proveedores.loc[datos.proveedores.proveedor_id.isin(proveedores_ids)].to_dict('records')
    validacion = metadata.get('validacion', {})
    avisos = [
        'Las recomendaciones requieren aprobación; no modifican órdenes de compra.',
        'El inventario futuro supone aplicar los reajustes y recibir el suministro recomendado en su periodo.',
        'No se modelan lotes mínimos, capacidad, caducidad ni restricciones contractuales de cancelación.',
        'El riesgo de proveedores lo evalúa JEV en cada caso de quiebre (/inventario/riesgo y Bandeja); no participa del forecasting.',
        'Las órdenes de compra registradas se reciben completas; sin eventos de recepción parcial no se reconstruyen saldos parciales.',
        *metadata.get('limitaciones', [])]
    if validacion and not validacion.get('supera_baseline_mae'):
        avisos.append('LightGBM no supera el baseline de 30 días en MAE: revisar validación antes de operar compras.')
    return PlanInventario(fecha_corte=corte.date(), objetivo_demanda=datos.objetivo,
        modelo_entrenado_hasta=metadata['entrenado_hasta'], meses_solicitados=int(pronostico.horizonte.max()),
        politica_cobertura=cobertura, evaluacion_proveedores_aplicada=bool(dias_adicionales),
        contexto_proveedores=contexto, validacion_modelo={k: v for k, v in validacion.items()
            if k in ('global', 'baseline_30d', 'por_horizonte', 'supera_baseline_mae')},
        advertencias=avisos, resultados=resultados)
