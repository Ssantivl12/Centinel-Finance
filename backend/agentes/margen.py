"""Alternativas de margen calculadas en Python y acotadas por OPE-POL-007 y COM-POL-002.

Toda alternativa incluye los pasos que exige la política (revisar el precio en plazo, escalar ventas bajo costo,
verificar un precio mal cargado) y ningún precio propuesto queda bajo costo ÷ (1 − margen mínimo de la línea).
El Analista y el Estratega explican y eligen; no fijan precios ni cifras.
"""
import os
from datetime import date

from agentes.acciones import filas, por_nombre
from contratos.paquete import Alternativa, ImpactoEsperado, PasoAccion
from datos import margen as m
from datos.clientes import evidencia as registrar

CONTEXTO_MARGEN = (
    "Control de margen de OPE-POL-007 y de la regla de metricas.yaml. Las cifras y la causa las calculó el sistema: "
    "el puente contable reparte la variación del margen entre costo, lista, precio fuera de lista, descuento hasta el "
    "tope, descuento sobre el tope y mezcla, y su suma es exacta. Explica qué pasó con esas cifras. Un alza registrada "
    "en los costos del proveedor sin una nueva vigencia de lista es un hecho observado, no una hipótesis. La reacción "
    "de la demanda a un cambio de precio no está medida en el kit: la banda con elasticidad 1 y 2 es un supuesto "
    "declarado y la simulación de pricing, si aparece, tiene confianza baja y sirve solo de contraste. Los precios de "
    "las alternativas ya cumplen el margen mínimo de la línea; no propongas precios ni cifras nuevas. Si el plazo de "
    "revisión de precio de la política venció, dilo. Una venta bajo costo exige aprobación escrita de Gerencia General, "
    "que el sistema no registra. Si la caída de una línea no tiene causa única, preséntala como diagnóstico pendiente y "
    "no inventes una causa.")

CONTEXTO_PRECIO = (
    "Ventas de un SKU a un precio unitario menor que la lista vigente sin descuento registrado. OPE-POL-007 pide "
    "precios alineados con los costos y COM-POL-002 prohíbe vender bajo costo sin aprobación escrita de Gerencia "
    "General. Si varios vendedores usan el mismo precio, preséntalo como posible precio mal cargado que debe "
    "verificarse, no como falta de un vendedor. Las medidas a cada vendedor las fija el control semanal de descuentos "
    "en su propio expediente y aquí no se duplican. Explica la fuga de margen con las cifras de la evidencia, sin "
    "afirmar intención ni causalidad.")

RESTRICCIONES_PRECIO = ['Ningún precio propuesto queda bajo costo ÷ (1 − margen mínimo de la línea) de OPE-POL-007.',
                        'La lista nueva es un borrador: no se publica sin aprobación.']


def _pesos(valor) -> str:
    return '$ ' + f'{valor:,.0f}'.replace(',', '.')


def _pct(valor) -> str:
    return f'{valor:.1f}'.replace('.', ',') + '%'


def _dia(valor) -> date:
    return date.fromisoformat(str(valor)[:10])


def evidencia(snapshot, alerta):
    consultas = m.evidencia_episodio(snapshot, alerta.episodio)
    if m.partes(alerta.episodio)[0] == 'costo' and os.getenv('MARGEN_SIMULACION_PRICING', '1') != '0':
        consultas.append(simulacion_pricing(snapshot, consultas))
    return consultas


def simulacion_pricing(snapshot, consultas):
    """Anexo opcional con el simulador CatBoost; si falta el artefacto o la fuente, deja registrado el motivo."""
    revision = por_nombre({q.query_id: q for q in consultas}, 'revision_precio_proveedor')
    resultados = []
    for f in filas(revision):
        if f['lista_revisada']:
            continue
        base = {'sku': f['sku'], 'fecha_alza': f['fecha_alza'], 'costo_nuevo_cop': f['costo_nuevo_cop']}
        try:
            from pricing.servicio import simular_alza
            r = simular_alza(f['sku'], _dia(f['fecha_alza']), f['costo_nuevo_cop'])
            resultados.append({**base, 'estado': r.estado, 'precio_actual_cop': r.precio_actual,
                               'precio_recomendado_cop': r.precio_recomendado,
                               'precio_minimo_viable_cop': r.precio_minimo_viable,
                               'precio_minimo_margen_cop': r.precio_minimo_margen,
                               'demanda_actual': r.demanda_actual, 'demanda_estimada': r.demanda_estimada,
                               'caida_demanda_pct': r.caida_demanda_pct, 'ganancia_actual_cop': r.ganancia_actual,
                               'ganancia_estimada_cop': r.ganancia_estimada,
                               'elasticidad_usada': r.curva.elasticidad_usada, 'peso_datos': r.curva.peso_datos,
                               'confianza': r.confianza.nivel, 'confianza_indicador': r.confianza.indicador,
                               'modelo_id': r.modelo_id, 'motivo': r.motivo})
        except Exception as exc:
            resultados.append({**base, 'estado': 'NO_DISPONIBLE', 'motivo': f'{type(exc).__name__}: {exc}'[:300]})
    return registrar('simulacion_pricing', snapshot.corte, resultados,
                     {**revision.parametros, 'alcance': 'Contraste de baja confianza: la elasticidad no está identificada en el kit.'})


def _pasos(ident, pasos):
    return [PasoAccion(paso_id=f'{ident}-{i}', tipo=t, descripcion=d, responsable=r,
                       depende_de=[f'{ident}-{i-1}'] if i else []) for i, (t, d, r) in enumerate(pasos)]


def alternativas_margen(consultas):
    nombres = {q.nombre for q in consultas.values()}
    if 'revision_precio_proveedor' in nombres:
        return _alternativas_alza(consultas)
    if 'precio_fuera_lista_sku' in nombres:
        return _alternativas_precio(consultas)
    if 'deriva_costos_linea' in nombres:
        return _alternativas_deriva(consultas)
    if 'kpi_margen_linea' in nombres:
        return _alternativas_linea(consultas)
    return []


def _alternativas_alza(consultas):
    revision = por_nombre(consultas, 'revision_precio_proveedor')
    opciones_q = por_nombre(consultas, 'opciones_precio')
    pendientes = [f for f in filas(revision) if not f['lista_revisada']]
    opciones = [o for o in filas(opciones_q) if o['sku'] in {f['sku'] for f in pendientes}]
    if not pendientes or not opciones:
        return []
    for o in opciones:
        if o['margen_piso_pct'] < o['margen_minimo_pct']-0.01 or o['margen_previo_pct'] < o['margen_minimo_pct']-0.01:
            raise ValueError(f"El precio propuesto para {o['sku']} incumple el margen mínimo")
    proveedor = revision.parametros['proveedor_id']
    fecha_alza = _dia(revision.parametros['fecha_alza'])
    r = m.reglas(fecha_alza)
    limite = _dia(pendientes[0]['fecha_limite'])
    vencida = pendientes[0]['estado_revision'] == 'vencida'
    skus = ', '.join(f['sku'] for f in pendientes)
    lineas = sorted({o['linea'] for o in opciones})
    plazo = max(1, min(30, (limite-revision.fecha_corte).days)) if not vencida else 1
    if vencida:
        revisar = (f"La revisión del precio de {skus} venció el {limite:%d/%m/%Y}: revisarla de inmediato y registrar el "
                   f"incumplimiento del plazo de {r.plazo_dias_habiles} días hábiles de OPE-POL-007.")
    else:
        revisar = (f"Revisar el precio de venta de {skus} antes del {limite:%d/%m/%Y}: {proveedor} subió el costo más de "
                   f"{_pct(r.umbral_alza_pct)} y OPE-POL-007 exige la revisión en {r.plazo_dias_habiles} días hábiles.")
    obligatorios = [('tarea', revisar, 'Comercial')]
    bajo_costo = [f for f in pendientes if f['lineas_bajo_costo_desde_alza']]
    if bajo_costo:
        n = sum(f['lineas_bajo_costo_desde_alza'] for f in bajo_costo)
        obligatorios.append(('tarea', f"Escalar a Gerencia General las {n} ventas bajo costo de "
                             f"{', '.join(f['sku'] for f in bajo_costo)} desde el alza para confirmar la aprobación escrita; "
                             'sin ella incumplen la prohibición de COM-POL-002.', 'Gerencia General'))
    permitida = 'OPE-POL-007: revisión de precios tras un alza de costo y margen mínimo de la línea'
    if bajo_costo:
        permitida += '; COM-POL-002: prohibición de vender bajo costo'

    def lista(clave):
        return '; '.join(f"{o['sku']} a {_pesos(o[f'lista_{clave}_cop'])} ({'+' if o[f'aumento_{clave}_pct'] >= 0 else ''}"
                         f"{_pct(o[f'aumento_{clave}_pct'])}, margen {_pct(o[f'margen_{clave}_pct'])})" for o in opciones)

    def impacto(clave, naturaleza='margen_recuperable_estimado'):
        total = sum(o[f'recuperacion_{clave}_mes_cop'] for o in opciones)
        banda = {e: sum(o[f'recuperacion_{clave}_e{e:g}_mes_cop'] for o in opciones) for e in m.ELASTICIDADES}
        return ImpactoEsperado(monto_cop=max(0, total), formula_id=f'recuperacion_lista_{clave}_volumen_constante',
            query_ids=[opciones_q.query_id, revision.query_id], naturaleza=naturaleza, horizonte_dias=30,
            supuestos=['Margen mensual adicional frente a no ajustar, con el volumen de los últimos 28 días (cota superior).',
                       *(f'Con elasticidad {e:g}: {_pesos(v)} al mes. Es un supuesto de sensibilidad, no una estimación de los datos.'
                         for e, v in banda.items())])

    def alternativa(ident, descripcion, clave, extra, riesgos, restricciones=()):
        return Alternativa(
            accion_id=ident, descripcion=descripcion,
            parametros={'proveedor_id': proveedor, 'skus': [o['sku'] for o in opciones],
                        'precios_lista': {o['sku']: o[f'lista_{clave}_cop'] for o in opciones}, 'nota': '', 'plazo_dias': plazo},
            impacto_esperado=impacto(clave), permitida_por=permitida, responsable='Gerencia Comercial',
            roles_permitidos=['gerencia'], restricciones=[*RESTRICCIONES_PRECIO, *restricciones], riesgos=riesgos,
            pasos=_pasos(ident, [*obligatorios, *extra]))

    def borrador(clave):
        return ('condicion_comercial', f"Preparar en borrador la nueva lista de {', '.join(lineas)}: {lista(clave)}.", 'Comercial')

    aviso = ('borrador_contacto', 'Informar a la fuerza de ventas y a los clientes de mayor volumen el ajuste de lista y su '
             'fecha de vigencia.', 'Gerencia Comercial')
    resultado = [alternativa(
        'ajustar_lista_piso_margen', f'Ajustar la lista al menor precio que cumple el margen mínimo de {", ".join(lineas)}.',
        'piso', [borrador('piso'), aviso],
        ['Un aumento de esta magnitud puede reducir el volumen; el kit no permite medir cuánto.'])]
    if any(o['lista_previo_cop'] > o['lista_piso_cop'] for o in opciones):
        resultado.append(alternativa(
            'restaurar_margen_previo', 'Ajustar la lista para recuperar el margen que tenía cada SKU antes del alza.',
            'previo', [borrador('previo'), aviso],
            ['Es el mayor aumento: más riesgo de perder volumen que con el piso de la política.']))
    objetivo = '; '.join(f"{o['sku']} a {_pesos(o['costo_objetivo_cop'])} (hoy {_pesos(o['costo_vigente_cop'])})" for o in opciones)
    resultado.append(alternativa(
        'piso_y_renegociar', f'Ajustar la lista al piso de margen y pedir a {proveedor} revertir o moderar el alza.', 'piso',
        [borrador('piso'), ('borrador_contacto', f"Solicitar a {proveedor} revertir el alza o un costo que permita el margen "
                            f"mínimo al precio actual: {objetivo}.", 'Compras'), aviso],
        ['La negociación puede no prosperar; el ajuste de lista sigue siendo necesario para cumplir la política.'],
        ['Si la renegociación prospera, revisar de nuevo la lista antes de publicarla.']))
    return resultado


def _alternativas_precio(consultas):
    resumen_q = por_nombre(consultas, 'precio_fuera_lista_sku')
    p = filas(resumen_q)[0]
    sku, precio, lista = p['sku'], _pesos(p['precio_unitario_cop']), _pesos(p['lista_vigente_cop'])
    obligatorios = [('tarea', f"Verificar con Control Comercial el precio cargado de {sku}: se facturó a {precio} con lista "
                     f"vigente de {lista} y sin descuento registrado.", 'Control Comercial')]
    if p['lineas_bajo_costo']:
        obligatorios.append(('tarea', f"Escalar a Gerencia General las {p['lineas_bajo_costo']} ventas bajo costo de {sku} "
                             'para confirmar la aprobación escrita; sin ella incumplen la prohibición de COM-POL-002.',
                             'Gerencia General'))
    corregir = ('condicion_comercial', f"Restablecer el precio de lista de {sku} ({lista}) y bloquear la facturación por "
                'debajo de la lista sin descuento registrado o aprobación especial.', 'Control Comercial')
    permitida = 'OPE-POL-007: precios alineados con los costos'
    if p['lineas_bajo_costo']:
        permitida += '; COM-POL-002: prohibición de vender bajo costo'
    activo = p['activo_ultimos_7_dias']
    impacto = ImpactoEsperado(
        monto_cop=p['fuga_mensual_cop'] if activo else p['fuga_cop'],
        formula_id='fuga_precio_fuera_lista_7d_por_30' if activo else 'fuga_precio_fuera_lista_observada',
        query_ids=[resumen_q.query_id], naturaleza='fuga_margen_evitable' if activo else 'margen_cedido_observado',
        horizonte_dias=30 if activo else None,
        supuestos=['Diferencia entre la lista con el descuento registrado y lo facturado.',
                   'Corregir el precio detiene la fuga; no recupera lo ya facturado.'])

    def alternativa(ident, descripcion, extra, riesgos):
        return Alternativa(accion_id=ident, descripcion=descripcion,
            parametros={'sku': sku, 'nota': '', 'plazo_dias': 2}, impacto_esperado=impacto, permitida_por=permitida,
            responsable='Control Comercial', roles_permitidos=['gerencia'],
            restricciones=['Las medidas a cada vendedor siguen en el control semanal de descuentos.'], riesgos=riesgos,
            pasos=_pasos(ident, [*obligatorios, corregir, *extra]))

    return [alternativa('corregir_precio_lista', f'Corregir el precio de {sku} y bloquear precios bajo la lista sin respaldo.', [],
                        ['Si el precio respondía a una negociación no registrada, corregirlo puede afectar a esos clientes.']),
            alternativa('corregir_y_revisar_facturacion',
                        f'Corregir el precio de {sku} y revisar las facturas emitidas con ese precio.',
                        [('tarea', f"Revisar con {p['vendedores']} y los clientes afectados las facturas emitidas a {precio} y "
                          'definir el tratamiento comercial.', 'Gerencia Comercial')],
                        ['Reclamar diferencias ya facturadas puede deteriorar la relación con los clientes.'])]


def _alternativas_deriva(consultas):
    q = por_nombre(consultas, 'deriva_costos_linea')
    filas_ = filas(q)
    linea = filas_[0]['linea']
    r = m.reglas(q.fecha_corte)
    bajo = [f for f in filas_ if f['margen_lista_pct'] < f['margen_minimo_pct']]
    pasos = [('tarea', f"Revisar el precio de venta de {', '.join(f['sku'] for f in filas_)} de {linea}: su costo acumula más "
              f"de {_pct(r.umbral_alza_pct)} sobre el costo con que se fijó la lista (OPE-POL-007).", 'Comercial')]
    if bajo:
        pasos.append(('condicion_comercial', f"Preparar en borrador la lista de {', '.join(f['sku'] for f in bajo)} para volver "
                      f"al margen mínimo de {linea} ({_pct(bajo[0]['margen_minimo_pct'])}).", 'Comercial'))
    return [Alternativa(
        accion_id='revisar_precios_por_deriva', descripcion=f'Revisar los precios de {linea} con costo acumulado sobre el umbral.',
        parametros={'linea': linea, 'skus': [f['sku'] for f in filas_], 'nota': '', 'plazo_dias': 10},
        impacto_esperado=ImpactoEsperado(monto_cop=sum(f['margen_perdido_mes_cop'] for f in filas_),
            formula_id='deriva_costo_por_unidades_30d', query_ids=[q.query_id], naturaleza='margen_recuperable_estimado',
            horizonte_dias=30, supuestos=['Alza acumulada del costo por el volumen reciente, si el precio la recupera completa.']),
        permitida_por='OPE-POL-007: revisión de precios tras alza de costo (lectura acumulada) y margen mínimo',
        responsable='Comercial', roles_permitidos=['gerencia'], restricciones=RESTRICCIONES_PRECIO,
        riesgos=['La política no precisa si el 5% es un salto o un acumulado; esta revisión aplica la lectura acumulada.'],
        pasos=_pasos('revisar_precios_por_deriva', pasos))]


def _alternativas_linea(consultas):
    kpi = por_nombre(consultas, 'kpi_margen_linea')
    k = filas(kpi)[0]
    linea = k['linea']
    nombres = {'mezcla': 'mezcla', 'costo': 'costo', 'lista': 'lista', 'fuera_lista': 'precio fuera de lista',
               'descuento': 'descuento', 'descuento_fuera_politica': 'descuento sobre el tope'}
    factores = []
    for f in filas(por_nombre(consultas, 'puente_margen_sku'))[:3]:
        if f['total_pp'] < 0:
            principal = min(nombres, key=lambda c: f[f'{c}_pp'])
            factores.append(f"{f['sku']} ({nombres[principal]})")
    detalle = ', '.join(factores) or 'sin un SKU dominante'
    pasos = [('tarea', f"Revisar con Comercial los factores de la caída del margen de {linea}: {detalle}.", 'Gerencia Comercial'),
             ('tarea', 'Si el factor es descuento, contrastarlo con el control semanal de descuentos; si es mezcla o costo, '
              'revisar surtido y precios de los SKU de menor margen.', 'Comercial')]
    return [Alternativa(
        accion_id='diagnostico_margen_linea', descripcion=f'Diagnosticar la caída del margen de {linea} con el puente contable.',
        parametros={'linea': linea, 'nota': '', 'plazo_dias': 5},
        impacto_esperado=ImpactoEsperado(monto_cop=None, formula_id='diagnostico_sin_beneficio_cuantificado',
            query_ids=[kpi.query_id], naturaleza='no_cuantificado',
            supuestos=['El diagnóstico no recupera margen por sí mismo; la exposición está en la alerta.']),
        permitida_por='metricas.yaml: margen_pct; OPE-POL-007: margen mínimo de la línea', responsable='Gerencia Comercial',
        roles_permitidos=['gerencia'], restricciones=['No cambia precios ni condiciones sin una nueva propuesta aprobada.'],
        riesgos=['Sin causa única, una medida general puede castigar SKU o vendedores que no explican la caída.'],
        pasos=_pasos('diagnostico_margen_linea', pasos))]
