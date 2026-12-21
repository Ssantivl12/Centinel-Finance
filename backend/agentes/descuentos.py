"""Medidas de COM-POL-002 para un vendedor que no pasa el control. Las decide la política, en código.

La evaluación de beneficio del Analista no entra aquí: ninguna alternativa omite una medida obligatoria.
"""
from agentes.acciones import filas, por_nombre
from contratos.paquete import Alternativa, ImpactoEsperado, PasoAccion
from vigia.descuentos import semana_de

CONTEXTO = (
    "Control semanal de descuentos de COM-POL-002. El resultado NO PASA y las medidas ya los fijó la política; "
    "no los decides tú ni los puedes cambiar. Además de explicar qué pasó, evalúa en evaluacion_beneficio si la "
    "práctica le trajo un beneficio real al negocio o es solo mala práctica. Usa la consulta de beneficio "
    "(ventas, margen, clientes nuevos y participación frente a los demás vendedores de su región) y la de "
    "clientes. Clasifica como solo_mala_practica si el margen no mejora frente a los pares o si las líneas "
    "fuera de política pesan poco en el crecimiento; como beneficio_aparente solo si ventas y margen crecen "
    "claramente más que los pares y ese crecimiento viene de las líneas o clientes con descuento fuera de "
    "política; y como no_concluyente si la evidencia es mixta o escasa. Esa evaluación es una justificación "
    "para el gerente: no excusa el incumplimiento, no sugiere omitir ni suavizar medidas y no prueba "
    "causalidad. Si la consulta de patrón común muestra el mismo precio fuera de lista en varios vendedores, "
    "dilo como posible precio mal cargado que debe verificarse, sin dejar de reportar el incumplimiento. Las "
    "ventas bajo costo exigen aprobación escrita de Gerencia General, que el sistema no registra.")


def evidencia(snapshot, alerta):
    from datos.descuentos import evidencia_vendedor
    return evidencia_vendedor(snapshot, alerta.entidad.entidad_id, semana_de(alerta))


def _paso(ident, i, tipo, descripcion, responsable):
    return PasoAccion(paso_id=f'{ident}-{i}', tipo=tipo, descripcion=descripcion, responsable=responsable,
                      depende_de=[f'{ident}-{i-1}'] if i else [])


def alternativas_descuentos(consultas):
    control_q = por_nombre(consultas, 'control_descuentos_semana')
    c = filas(control_q)[0]
    if c['resultado'] == 'PASA':
        return []
    patron = filas(por_nombre(consultas, 'patron_comun_precio'))
    v = c['vendedor_id']; semana = f"del {c['semana_inicio']} al {c['semana_fin']}"
    obligatorios = [
        ('borrador_contacto', f"Notificar a {v} que la semana {semana} no pasó el control de COM-POL-002: "
         f"{c['lineas_fuera_politica']} líneas con descuento sobre el tope sin la aprobación que exige la política.",
         'Gerencia Comercial'),
        ('tarea', 'Registrar la semana como no conforme en la revisión semanal de descuentos por vendedor y región.',
         'Control Comercial')]
    if c['pierde_facultad_cotizar']:
        obligatorios.append(('condicion_comercial', f"Retirar a {v} la facultad de cotizar sin revisión previa: "
            f"acumula {c['semanas_consecutivas_no_pasa']} semanas seguidas fuera de política.", 'Gerencia Comercial'))
    if c['lineas_bajo_costo']:
        obligatorios.append(('tarea', f"Escalar a Gerencia General las {c['lineas_bajo_costo']} ventas bajo costo de la "
            'semana para confirmar si hubo aprobación escrita; sin ella incumplen la prohibición.', 'Gerencia General'))
    if patron:
        skus = ', '.join(sorted({p['sku'] for p in patron}))
        obligatorios.append(('tarea', f'Verificar con Control Comercial si el precio de {skus} estaba mal cargado: '
            'otros vendedores usaron el mismo precio. No suspende las medidas anteriores.', 'Control Comercial'))
    restricciones = ['No modifica el resultado del control ni las medidas que exige COM-POL-002.',
                     'La evaluación de beneficio es contexto para decidir; no exime del cumplimiento.']
    if c['pierde_facultad_cotizar']:
        restricciones.append('La revisión previa de cotizaciones es obligatoria por semanas consecutivas fuera de política.')
    permitida = 'COM-POL-002: topes por segmento, aprobación especial y monitoreo semanal'
    if c['lineas_bajo_costo']:
        permitida += '; prohibición de vender bajo costo'

    def alternativa(ident, descripcion, extra, riesgos):
        pasos = [*obligatorios, *extra]
        return Alternativa(accion_id=ident, descripcion=descripcion,
            parametros={'vendedor_id': v, 'nota': '', 'plazo_dias': 2},
            impacto_esperado=ImpactoEsperado(monto_cop=c['exceso_descuento_cop'],
                formula_id='exceso_descuento_sobre_tope_semana', query_ids=[control_q.query_id],
                naturaleza='margen_cedido_observado', horizonte_dias=7,
                supuestos=['Margen cedido sobre el tope en la semana revisada.',
                           'La medida busca que no se repita; no recupera ese margen.']),
            permitida_por=permitida, responsable='Gerencia Comercial', roles_permitidos=['gerencia'],
            restricciones=restricciones, riesgos=riesgos,
            pasos=[_paso(ident, i, *p) for i, p in enumerate(pasos)])

    resultado = [alternativa('aplicar_politica_descuentos', 'Aplicar las medidas de COM-POL-002 al vendedor.', [],
        ['Si el origen fue un precio mal cargado, el vendedor puede percibir la medida como injusta; '
         'la verificación de precios no la suspende.'])]
    if c['lineas_aprobables']:
        resultado.append(alternativa('aplicar_politica_y_canalizar_aprobaciones',
            'Aplicar las medidas de COM-POL-002 y canalizar los negocios que lo justifiquen por aprobación especial.',
            [('tarea', f"Indicar a {v} que los negocios que justifiquen superar el tope se presenten antes a Gerencia "
              'Comercial para aprobación especial, hasta el tope especial del segmento. La aprobación no es retroactiva.',
              'Gerencia Comercial')],
            ['Canalizar aprobaciones puede mantener descuentos altos si no se exige justificar cada negocio.']))
    return resultado
