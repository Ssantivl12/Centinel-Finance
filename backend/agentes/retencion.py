"""Acciones comerciales. La evidencia de cartera impone límites sin reemplazar su caso."""
from decimal import Decimal

from agentes.acciones import filas, por_nombre
from contratos.paquete import Alternativa, ImpactoEsperado, PasoAccion
from datos.clientes import MARGENES, TOPES


def validar_oferta(*, segmento, linea, cantidad, precio, costo, descuento, existencia,
                   dias_mora=0, supera_cupo=False, contado=False, aprobacion_especial=False):
    """Simulación sin permisos implícitos. No habilita excepciones por aprobación genérica."""
    q,p,c,d=map(lambda x:Decimal(str(x)),(cantidad,precio,costo,descuento))
    if q<=0 or p<=0 or c<0 or d<0 or d>=100: raise ValueError('Valores comerciales inválidos')
    if dias_mora>60: raise ValueError('FIN-POL-004: despachos bloqueados')
    if dias_mora>30 and not contado: raise ValueError('FIN-POL-004: pedidos solo de contado')
    if supera_cupo and not contado: raise ValueError('Se requiere autorización financiera independiente')
    if existencia is None or q>Decimal(str(existencia)): raise ValueError('Disponibilidad insuficiente o desconocida')
    if d>TOPES[segmento]+(3 if aprobacion_especial else 0): raise ValueError('COM-POL-002: descuento no autorizado')
    neto=q*p*(1-d/100); margen=neto-q*c; margen_pct=100*margen/neto
    if margen<0: raise ValueError('Venta bajo costo: requiere expediente de excepción escrito')
    if margen_pct<MARGENES[linea]: raise ValueError('OPE-POL-007: margen inferior al mínimo')
    return {'venta_neta_cop':round(neto),'margen_cop':round(margen),'margen_pct':float(margen_pct),
            'costo_descuento_cop':round(q*p-neto),'beneficio_recuperacion_cop':None}


def alternativas_retencion(consultas):
    actividad=por_nombre(consultas,'actividad_cliente'); cid=filas(actividad)[0]['cliente_id']
    exposicion=por_nombre(consultas,'exposicion_comercial')
    por_tipo={q.nombre:q for q in consultas.values()}
    cartera=filas(por_tipo['contexto_cartera'])[0] if 'contexto_cartera' in por_tipo else None
    productos=filas(por_tipo['productos_habituales']) if 'productos_habituales' in por_tipo else []
    def alternativa(ident,descripcion,pasos,restricciones,riesgos):
        return Alternativa(accion_id=ident,descripcion=descripcion,
            parametros={'cliente_id':cid,'nota':'','plazo_dias':2},
            impacto_esperado=ImpactoEsperado(formula_id='beneficio_no_estimable_sin_resultados',
                query_ids=[exposicion.query_id],naturaleza='no_cuantificado',horizonte_dias=30,
                supuestos=['No existen resultados de intervenciones para estimar una recuperación atribuible.']),
            permitida_por='Catálogo comercial: tarea diagnóstica; no modifica condiciones ni concede excepciones',
            responsable='Comercial',roles_permitidos=['comercial','gerencia'],riesgos=riesgos,restricciones=restricciones,
            pasos=[PasoAccion(paso_id=f'{ident}-{i}',tipo=tipo,descripcion=texto,responsable=responsable,
                     depende_de=[f'{ident}-{i-1}'] if i>0 else [])
                   for i,(tipo,texto,responsable) in enumerate(pasos)])
    resultado=[alternativa('contacto_diagnostico','Contactar al cliente y verificar el motivo del cambio comercial.',
        [('borrador_contacto','Confirmar necesidades, calendario y posible cambio de canal o vendedor.','Comercial'),
         ('tarea','Registrar motivo o evidencia faltante y seguir recompra, ventas y margen; '
          'si la causa sigue desconocida, investigar si el patrón persiste o se extiende.','Comercial')],
        ['No promete crédito, descuentos ni disponibilidad.'],
        ['La causa todavía no está confirmada; el contacto consume capacidad y puede ser innecesario si es calendario.',
         'Si el deterioro persiste podrían caer ventas y margen; no se estima pérdida ni recuperación causal.'])]
    grupos=filas(por_tipo['cohortes_churn']) if 'cohortes_churn' in por_tipo else []
    coincidentes=[g for g in grupos if cid in g['clientes_afectados'].split(', ')]
    if coincidentes:
        dimensiones=', '.join(sorted({g['dimension']+': '+g['valor'] for g in coincidentes}))
        resultado.append(alternativa('investigacion_patron','Investigar coincidencias colectivas con causa desconocida.',
            [('tarea',f'Revisar cohortes compartidas ({dimensiones}), cronología y clientes afectados y no afectados.','Comercial'),
             ('tarea','Contrastar suministro, precios, calendario y atención; registrar evidencia faltante y '
              'programar revisión del patrón antes de atribuir una causa.','Comercial')],
            ['No atribuye responsabilidad a vendedor/proveedor ni autoriza descuentos o cambios de crédito.',
             'No sumar la exposición de cohortes superpuestas.'],
            ['Una coincidencia puede ser variación común; culpar sin evidencia puede inducir medidas perjudiciales.',
             'Si existe un problema compartido podría extenderse; investigarlo requiere tiempo comercial.']))
    if cartera and (cartera['max_dias_vencido']>15 or cartera['supera_cupo']):
        resultado.append(alternativa('coordinacion_cartera','Coordinar el contacto comercial con el responsable de Cartera.',
            [('tarea','Consultar el expediente independiente de cartera y sus restricciones vigentes.','Cartera'),
             ('borrador_contacto','Preparar contacto comercial sujeto al dictamen de Cartera.','Comercial')],
            [cartera['restriccion'],'Esta alternativa no modifica ni resuelve la alerta de mora.'],
            ['Una restricción crediticia puede limitar las opciones comerciales; no prueba la causa del abandono.']))
    if any(p['baja_cobertura'] for p in productos):
        resultado.append(alternativa('revision_abastecimiento','Revisar disponibilidad antes de ofrecer reposición.',
            [('tarea','Revisar disponibilidad de productos habituales y coordinar con Compras.','Compras'),
             ('borrador_contacto','Preparar contacto tras confirmar suministro.','Comercial')],
            ['No comprometer entregas sin disponibilidad confirmada.'],
            ['La cobertura actual no demuestra que un faltante histórico haya causado la inactividad.']))
    resultado.append(alternativa('revision_propuesta_comercial','Preparar una revisión de propuesta comercial.',
        [('tarea','Confirmar con el cliente productos, cantidades y condiciones requeridas.','Comercial'),
         ('tarea','Simular margen, descuento, disponibilidad y crédito antes de cotizar.','Comercial')],
        ['Requiere datos de oferta y validación determinista antes de cualquier cotización.',
         'No autoriza descuentos ni excepciones de cartera.'],['El beneficio de una oferta todavía no es cuantificable.']))
    return resultado
