"""Maximiza la ganancia esperada con precio acotado por margen mínimo y aumento máximo."""
from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
import math

import numpy as np
import pandas as pd

from contratos.pricing import (ConfianzaPricing, CurvaDemanda, EscenarioPrecio, ResultadoPricing,
    SolicitudPricing)
from pricing.datos import DatosInsuficientes, contexto_futuro, precio_vigente
from conocimiento.catalogo import PoliticaInvalida, margen_minimo as margen_documental

ANCHO_CONFIABLE_PCT = 30.0


def _centavos(valor, redondeo=ROUND_CEILING):
    return float(Decimal(str(valor)).quantize(Decimal('.01'),rounding=redondeo))


def _curva(modelo, base, precios, referencia, desde):
    """Demanda total por precio (ascendente). Desde el precio actual, envolvente inferior por fila:
    la demanda nunca sube con el precio."""
    union = pd.concat([base.assign(precio_indice=p/referencia) for p in precios], ignore_index=True)
    brutas = np.asarray(modelo.predecir(union),dtype=float).reshape(len(precios),len(base))
    if not np.isfinite(brutas).all() or np.any(brutas < 0):
        raise DatosInsuficientes('Predicciones de demanda inválidas')
    i = next(k for k,p in enumerate(precios) if p >= desde)
    ajustadas = brutas.copy()
    ajustadas[i:] = np.minimum.accumulate(brutas[i:],axis=0)
    return brutas.sum(axis=1), ajustadas.sum(axis=1), bool(np.any(brutas-ajustadas > 1e-7))


def simular(datos, panel, modelo, solicitud: SolicitudPricing):
    corte = solicitud.fecha_corte; sku = solicitud.sku; horizonte = solicitud.horizonte_dias
    if datos.corte != corte:
        raise DatosInsuficientes('El corte de datos no coincide con la solicitud')
    if date.fromisoformat(modelo.metadata['entrenado_hasta']) > corte:
        raise DatosInsuficientes('El modelo fue entrenado con datos posteriores al corte solicitado')
    if sku not in modelo.metadata['soporte_por_sku']:
        raise DatosInsuficientes('SKU sin soporte en el modelo global entrenado')
    producto = datos.tablas['productos'].loc[lambda x: x.sku == sku]
    if len(producto) != 1:
        raise DatosInsuficientes('SKU desconocido o duplicado en catálogo')
    linea = producto.iloc[0].linea
    politicas = datos.tablas['ref_margen_minimo_linea'].loc[lambda x: x.linea == linea]
    if len(politicas) != 1:
        raise DatosInsuficientes('Falta un margen mínimo único para la línea')
    margen_minimo = float(politicas.iloc[0].margen_minimo_pct)
    if not 0 <= margen_minimo < 100:
        raise DatosInsuficientes('Margen mínimo fuera del rango válido')
    try:
        minimo_documento = margen_documental(str(linea), corte)
    except PoliticaInvalida as exc:
        raise DatosInsuficientes(str(exc)) from exc
    margen_referencia = margen_minimo
    margen_minimo = max(margen_referencia, minimo_documento)
    historial = panel[panel.sku == sku]
    if historial.empty or historial.fecha.min() > pd.Timestamp(corte)-pd.Timedelta(days=27):
        raise DatosInsuficientes('Faltan 28 días completos para comparar ganancia histórica')
    reciente = historial[historial.fecha > pd.Timestamp(corte)-pd.Timedelta(days=28)]
    hoy = historial[historial.fecha == pd.Timestamp(corte)]
    if hoy.empty or not hoy.stock_conocido.all():
        raise DatosInsuficientes('Falta inventario por bodega al corte')
    vigente = precio_vigente(panel,sku,corte)
    costo_anterior = vigente['costo']; lista = vigente['lista']; referencia = vigente['lista_referencia']
    actual = _centavos(vigente['precio_neto'])
    nueva = solicitud.nuevo_costo
    piso = _centavos(Decimal(str(nueva))/(1-Decimal(str(margen_minimo))/100))
    techo = _centavos(actual*(1+solicitud.aumento_max_pct/100),ROUND_FLOOR)
    grilla = {_centavos(p) for p in np.linspace(actual,techo,solicitud.puntos_grid)}
    if actual <= piso <= techo:
        grilla.add(piso)
    grilla = sorted(p for p in grilla if actual <= p <= techo)
    base = contexto_futuro(panel,sku,corte,horizonte,actual)

    soporte = modelo.metadata['soporte_por_sku'][sku]
    bajo = soporte['precio_indice_p05']*referencia; alto = soporte['precio_indice_p95']*referencia
    precios = sorted(set(grilla) | {bajo, alto})
    brutas, ajustadas, ajuste = _curva(modelo,base,precios,referencia,actual)
    modelo_por_precio = dict(zip(precios,brutas)); curva = dict(zip(precios,ajustadas))
    salto = math.log(alto/bajo) if bajo > 0 else 0
    elasticidad_modelo = (max(0.,min(6.,-math.log(curva[alto]/curva[bajo])/salto))
        if salto > .005 and curva[alto] > 0 and curva[bajo] > 0 else None)
    peso = 0. if elasticidad_modelo is None else min(1.,soporte['variacion_precio_pct']/ANCHO_CONFIABLE_PCT)
    elasticidad = peso*(elasticidad_modelo or 0)+(1-peso)*solicitud.elasticidad_referencia

    def demanda(precio):
        return curva[precio] if precio <= alto else curva[alto]*(precio/alto)**-elasticidad

    demanda_actual = float(base.groupby('bodega_id').media_28d.first().sum()*horizonte)
    ganancia_historica = (actual-costo_anterior)*demanda_actual
    escenarios = []
    for precio in grilla:
        q = demanda(precio); ganancia = (precio-nueva)*q
        escenarios.append(EscenarioPrecio(precio=precio,margen_pct=100*(1-nueva/precio),
            demanda_modelo=float(modelo_por_precio[precio]),demanda_estimada=float(q),ganancia_esperada=float(ganancia),
            cumple_margen=precio+1e-9 >= piso,mantiene_ganancia=ganancia+1e-8 >= ganancia_historica,
            extrapolado=not bajo-1e-9 <= precio <= alto+1e-9))
    q_actual = escenarios[0].demanda_estimada
    elegibles = [e for e in escenarios if e.cumple_margen]
    mejor = max(elegibles,key=lambda e:(e.ganancia_esperada,-e.precio),default=None)
    viable = mejor is not None and mejor.mantiene_ganancia
    minimo = next((e for e in elegibles if e.mantiene_ganancia), None)
    caida = 100*(mejor.demanda_estimada/q_actual-1) if mejor and q_actual > 0 else None
    if viable:
        motivo = ('El precio recomendado cumple el margen mínimo de la línea y su ganancia esperada '
                  'iguala o supera la ganancia histórica.')
    elif mejor is None:
        motivo = (f'El precio mínimo que exige el margen de la línea ({piso:.2f}) supera el aumento '
                  f'máximo permitido ({techo:.2f}).')
    elif max((e.precio-nueva)*q_actual for e in elegibles)+1e-8 >= ganancia_historica:
        motivo = ('Subir el precio compensaría el nuevo costo si la demanda se mantuviera, pero la caída '
                  f'estimada de demanda ({caida:.1f}% en el precio de mayor ganancia) impide recuperar la '
                  'ganancia histórica dentro del aumento máximo.')
    else:
        motivo = ('Aun sin caída de demanda, ningún precio dentro del aumento máximo recupera la ganancia '
                  'histórica con el nuevo costo.')

    advertencias = []
    if margen_referencia != minimo_documento:
        advertencias.append(f'El margen de referencia ({margen_referencia:g}%) difiere de OPE-POL-007 '
                            f'({minimo_documento:g}%); se aplica el mayor: {margen_minimo:g}%.')
    margen_nuevo = 100*(1-nueva/actual)
    if margen_nuevo < margen_minimo:
        advertencias.append(f'Con el nuevo costo y el precio actual el margen queda en {margen_nuevo:.1f}%, '
                            f'bajo el mínimo de la línea {linea} ({margen_minimo:g}%).')
    anclada = max(((e.precio-nueva)*demanda_actual*e.demanda_estimada/q_actual for e in elegibles
                   if q_actual > 0), default=None)
    sensible_nivel = anclada is not None and (anclada+1e-8 >= ganancia_historica) != viable
    if sensible_nivel:
        advertencias.append(f'El estado depende del nivel pronosticado: con la demanda reciente sería '
                            f'{"VIABLE" if not viable else "INVIABLE"}.')
    stock = float(hoy.existencia_final.clip(lower=0).sum())
    diaria = (mejor.demanda_estimada if mejor else q_actual)/horizonte
    cobertura = stock/diaria if diaria > 0 else None
    if cobertura is not None and cobertura < horizonte:
        advertencias.append(f'El stock actual ({stock:.0f} u) cubre {cobertura:.0f} de {horizonte} días de demanda '
                            'estimada; sin reposición la venta quedaría limitada. Es abastecimiento, no cambia el estado.')
    censurados = int(reciente.censurado_stock.sum())
    if censurados:
        advertencias.append(f'{censurados} días-bodega con quiebre o sin inventario en los últimos 28 días '
                            'se excluyeron de la demanda actual en lugar de leerse como demanda baja.')

    evaluado = mejor.precio if mejor else actual
    score = .25+.6*peso
    motivos = [f'El precio esperado del SKU varió {soporte["variacion_precio_pct"]:.1f}% (p05 a p95); '
               f'{100*(1-peso):.0f}% de la elasticidad usada es la de referencia, no un dato observado.',
               'Relación observacional: la confianza no valida una elasticidad causal.']
    if evaluado > alto+1e-9:
        score = min(score,.5)
        motivos.append(f'El precio evaluado está {100*(evaluado/alto-1):.1f}% sobre el máximo observado; '
                       'ahí la demanda es extrapolada.')
    if ajuste:
        score = min(score,.4); motivos.append('Se corrigieron oscilaciones del modelo con una envolvente decreciente.')
    if soporte['dias_con_venta'] < 30:
        score = min(score,.3); motivos.append('Pocos días con venta para este SKU.')
    if censurados/len(reciente) > .1:
        score = min(score,.4); motivos.append('Más del 10% del historial reciente está censurado por stock.')
    met = modelo.metadata['evaluacion']
    wape = met['modelo']['wape']; wape_base = met['baseline_media_28d']['wape']
    if wape is None or wape > .35 or (wape_base is not None and wape > wape_base):
        score = min(score,.4)
        motivos.append('En la validación a 28 días el modelo tuvo error alto o no mejoró a la media reciente.')
    error_sku = soporte.get('error_horizonte_pct')
    if error_sku is None or error_sku > 40:
        score = min(score,.35)
        motivos.append('El pronóstico a 28 días de este SKU falló por más de 40% en validación o no pudo medirse.')
    if demanda_actual > 0 and abs(q_actual/demanda_actual-1) > .3:
        score = min(score,.4)
        motivos.append(f'A precio actual el modelo espera {100*(q_actual/demanda_actual-1):+.0f}% frente a la demanda '
                       'reciente (estacionalidad o sesgo).')
    if sensible_nivel:
        score = min(score,.35); motivos.append('El estado cambia si la demanda se ancla a la reciente.')
    if (corte-date.fromisoformat(modelo.metadata['entrenado_hasta'])).days > 30:
        score = min(score,.3); motivos.append('Modelo con más de 30 días de antigüedad al corte.')
    nivel = 'alta' if score >= .7 else 'media' if score >= .4 else 'baja'

    return ResultadoPricing(sku=sku,fecha_corte=corte,horizonte_dias=horizonte,
        modelo_id=modelo.metadata['modelo_id'],datos_sha256=datos.huella,
        precio_actual=actual,precio_lista_actual=lista,costo_anterior=costo_anterior,nuevo_costo=nueva,
        precio_recomendado=mejor.precio if viable else None,
        precio_lista_sugerido=_centavos(mejor.precio/vigente['factor_neto']) if viable else None,
        precio_mejor_evaluado=mejor.precio if mejor else None,
        porcentaje_aumento=100*(mejor.precio/actual-1) if mejor else None,
        precio_minimo_viable=minimo.precio if minimo else None,
        aumento_minimo_viable_pct=100*(minimo.precio/actual-1) if minimo else None,
        demanda_actual=demanda_actual,unidades_vendidas_28d=float(reciente.cantidad.sum()),
        demanda_modelo_precio_actual=q_actual,
        demanda_estimada=mejor.demanda_estimada if mejor else None,caida_demanda_pct=caida,
        ganancia_actual=ganancia_historica,ganancia_sin_ajuste=escenarios[0].ganancia_esperada,
        ganancia_estimada=mejor.ganancia_esperada if mejor else None,
        margen_actual_pct=100*(1-costo_anterior/actual),margen_con_nuevo_costo_pct=margen_nuevo,
        margen_minimo_pct=margen_minimo,caida_margen_pp=100*(nueva-costo_anterior)/actual,
        deterioro_margen=nueva > costo_anterior,precio_minimo_margen=piso,
        stock_actual=stock,cobertura_dias=cobertura,dias_censurados_stock=censurados,
        curva=CurvaDemanda(precio_min_observado=bajo,precio_max_observado=alto,
            variacion_precio_historica_pct=soporte['variacion_precio_pct'],elasticidad_modelo=elasticidad_modelo,
            elasticidad_referencia=solicitud.elasticidad_referencia,elasticidad_usada=elasticidad,
            peso_datos=peso,ajuste_monotonia=ajuste),
        estado='VIABLE' if viable else 'INVIABLE',motivo=motivo,
        confianza=ConfianzaPricing(nivel=nivel,indicador=score,motivos=motivos),
        advertencias=advertencias,escenarios=escenarios,supuestos=[
            'Precios netos unitarios y ganancia bruta en COP; sin impuestos, costos fijos, logística ni canibalización.',
            'Precio actual: lista vigente con la mezcla de descuentos de los últimos 28 días; el precio de lista '
            'sugerido conserva esa mezcla.',
            'Ganancia actual = (precio actual - costo anterior) x demanda actual; ganancia esperada = '
            '(precio - nuevo costo) x demanda estimada.',
            'Demanda actual: promedio diario de los días con stock de los últimos 28, por bodega, llevado al horizonte.',
            'Demanda estimada: CatBoost global en el rango de precios observado del SKU; por encima, se prolonga desde '
            'el máximo observado con la elasticidad usada (mezcla de la del modelo y la de referencia según la '
            'variación histórica de precios).',
            'El stock no limita la demanda estimada ni el estado; la cobertura se informa como advertencia.',
            'Contexto de demanda y mezcla comercial congelado al corte; solo avanza el calendario.',
            'INVIABLE: ningún precio que cumpla el margen mínimo, hasta el aumento máximo, alcanza la ganancia actual. '
            'Demanda y ganancia estimadas describen entonces el mejor precio evaluado, que no se recomienda.',
            'VIABLE/INVIABLE es un resultado condicional de la simulación, no garantía causal ni autorización de cambio.',
            'Bodega inferida por ciudad; el stock solo marca días censurados, nunca predice demanda.'])
