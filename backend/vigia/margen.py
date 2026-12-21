"""Detector de margen: una alerta por causa (alza de costo, precio fuera de lista) y la caída de línea como síntoma.

La política (OPE-POL-007, COM-POL-002) decide qué es una causa y su plazo; la regla de metricas.yaml decide
cuándo cae el margen de una línea. Si una causa ya detectada explica la caída, no se crea otra alerta: se anota
en la bitácora. Las revisiones de deriva acumulada y de mínimo estructural van al Digest, una vez por mes.
"""
import hashlib
from datetime import date, datetime, timezone

from contratos.alerta import (Alerta, CambioEstado, Confianza, Detector, Entidad, Impacto, Metrica, PoliticaRef,
                              TipoAlerta)
from datos import margen as m

DETECTOR = Detector(detector_id='control_margen', detector_version='1.0')
PREFIJO = {TipoAlerta.margen_erosion: 'MG', TipoAlerta.precio_fuera_lista: 'PL'}
ACTIVOS = ('activo', 'en_observacion')


def id_alerta(tipo: str, episodio: str) -> str:
    return f"{PREFIJO[TipoAlerta(tipo)]}-{hashlib.sha256(episodio.encode()).hexdigest()[:12]}"


def tipo_de(episodio: str) -> TipoAlerta:
    return TipoAlerta.precio_fuera_lista if m.partes(episodio)[0] == 'precio' else TipoAlerta.margen_erosion


def alerta_de_causa(episodio: str) -> str | None:
    """Alerta de margen de una causa; None para la del control de descuentos, que tiene expedientes por vendedor."""
    return id_alerta(tipo_de(episodio), episodio) if episodio.startswith('margen:') else None


def _num(valor, decimales=1) -> str:
    texto = f'{valor:,.{decimales}f}'.replace(',', '_').replace('.', ',').replace('_', '.')
    return texto


def _pesos(valor) -> str:
    return '$ ' + _num(valor, 0)


def _q(consultas, nombre):
    return next(q for q in consultas if q.nombre == nombre)


def _fila(consulta, i=0) -> dict:
    return dict(zip(consulta.columnas, consulta.filas[i])) if consulta.filas else {}


def _base(tipo, episodio, entidad, titulo, severidad, bandeja, impacto, confianza, metricas, consultas, politicas,
          snapshot, ahora, clave_causa, agrupadas=1, estado_episodio='activo') -> Alerta:
    return Alerta(alert_id=id_alerta(tipo, episodio), tipo=tipo, entidad=entidad, clave_causa=clave_causa,
                  alertas_agrupadas=agrupadas, episodio=episodio, titulo=titulo, severidad=severidad, bandeja=bandeja,
                  impacto=impacto, confianza=confianza, metricas=metricas, evidence_refs=[q.query_id for q in consultas],
                  politica_refs=politicas, detector=DETECTOR, fecha_simulada=snapshot.corte, estado='nueva',
                  historial_estados=[CambioEstado(estado='nueva', actor='vigia', en=ahora)], creada_en=ahora,
                  data_version=snapshot.version, estado_episodio=estado_episodio)


def titulo_alza(e: dict) -> str:
    alzas = {f['alza_pct'] for f in e['filas']}
    porcentaje = f"{_num(e['alza_max_pct'])}%" if len(alzas) == 1 else f"hasta {_num(e['alza_max_pct'])}%"
    base = f"{e['proveedor_id']} subió {porcentaje} el costo de {len(e['skus'])} SKU de {', '.join(e['lineas'])}"
    if e['estado'] == 'revisada':
        return f"{base}: la lista ya se revisó; confirmar el cierre"
    if e['estado'] == 'vencida':
        return f"{base} y la revisión de precio venció el {e['fecha_limite']:%d/%m} sin ajuste de lista"
    return f"{base} sin ajuste de lista: la revisión de precio vence el {e['fecha_limite']:%d/%m}"


def _alerta_alza(snapshot, e: dict, consultas, ahora) -> Alerta:
    revision, proyeccion = _q(consultas, 'revision_precio_proveedor'), _q(consultas, 'margen_proyectado_linea')
    r = m.reglas(e['fecha_alza'])
    metricas = [
        Metrica(nombre='alza_costo_max_pct', valor=e['alza_max_pct'], unidad='%', query_id=revision.query_id,
                umbral=f'más de {_num(r.umbral_alza_pct, 0)}%: revisar el precio en {r.plazo_dias_habiles} días hábiles'),
        Metrica(nombre='skus_afectados', valor=len(e['skus']), unidad='SKU', query_id=revision.query_id),
        Metrica(nombre='dias_habiles_restantes', valor=e['dias_habiles_restantes'], unidad='días hábiles',
                umbral=f"vence el {e['fecha_limite']:%d/%m/%Y}", query_id=revision.query_id),
        Metrica(nombre='margen_perdido_mes_cop', valor=e['margen_perdido_mes_cop'], unidad='COP',
                query_id=revision.query_id)]
    for i, fila in enumerate(proyeccion.filas):
        p = dict(zip(proyeccion.columnas, fila))
        if p['margen_proyectado_pct'] is not None:
            metricas.append(Metrica(nombre=f"margen_proyectado_{p['linea']}_pct", valor=p['margen_proyectado_pct'],
                                    linea_base=p['margen_28d_pct'], unidad='%', query_id=proyeccion.query_id,
                                    umbral=f"mínimo {_num(p['margen_minimo_pct'], 0)}% (OPE-POL-007)"))
    politicas = [PoliticaRef(codigo='OPE-POL-007', seccion='Revisión de precios')]
    if e['ventas_bajo_costo']:
        politicas.append(PoliticaRef(codigo='COM-POL-002', seccion='Prohibiciones'))
    episodio = m.episodio_alza(e['proveedor_id'], e['fecha_alza'])
    return _base(
        TipoAlerta.margen_erosion, episodio,
        Entidad(tipo_entidad='proveedor', entidad_id=e['proveedor_id'],
                etiqueta=f"Proveedor {e['proveedor_id']} · {', '.join(e['lineas'])}"),
        titulo_alza(e), 'critica' if e['estado'] == 'vencida' else 'alta', 'bandeja',
        Impacto(monto_cop=e['margen_perdido_mes_cop'], tipo_impacto='recuperable', formula_id='alza_costo_por_unidades_30d',
                query_ids=[revision.query_id], horizonte_dias=30, exposicion_id=episodio,
                supuestos=['Margen mensual que el alza le quita al precio actual, con el ritmo de unidades de los últimos 28 días.',
                           'Volumen constante: no incluye la reacción de la demanda a un cambio de precio.']),
        Confianza(nivel='alta', naturaleza='regla_de_politica',
                  motivo='El alza y la falta de ajuste de la lista son hechos registrados; la pérdida mensual supone volumen constante.'),
        metricas, consultas, politicas, snapshot, ahora, f"proveedor:{e['proveedor_id']}", len(e['skus']),
        'en_observacion' if e['estado'] == 'revisada' else 'activo')


def _alerta_precio(snapshot, episodio: str, consultas, ahora) -> Alerta:
    q = _q(consultas, 'precio_fuera_lista_sku')
    p = _fila(q)
    activo = p['activo_ultimos_7_dias']
    desde = date.fromisoformat(str(p['desde'])[:10])
    titulo = (f"{p['sku']} se facturó a {_pesos(p['precio_unitario_cop'])} con lista de {_pesos(p['lista_vigente_cop'])} "
              f"y sin descuento registrado: {p['lineas']} líneas de {p['numero_vendedores']} "
              f"{'vendedor' if p['numero_vendedores'] == 1 else 'vendedores'} desde el {desde:%d/%m}")
    if p['lineas_bajo_costo']:
        titulo += f"; {p['lineas_bajo_costo']} bajo costo"
    if not activo:
        titulo += '. Sin ventas a ese precio en los últimos 7 días: confirmar el cierre'
    politicas = [PoliticaRef(codigo='OPE-POL-007', seccion='Objetivo')]
    if p['lineas_bajo_costo']:
        politicas.append(PoliticaRef(codigo='COM-POL-002', seccion='Prohibiciones'))
    metricas = [
        Metrica(nombre='lineas_fuera_lista', valor=p['lineas'], unidad='líneas', query_id=q.query_id,
                umbral='precio unitario distinto de la lista vigente sin descuento registrado'),
        Metrica(nombre='numero_vendedores', valor=p['numero_vendedores'], unidad='vendedores', query_id=q.query_id,
                umbral='2 o más: posible precio mal cargado'),
        Metrica(nombre='descuento_efectivo_pct', valor=p['descuento_efectivo_pct'], unidad='%', query_id=q.query_id),
        Metrica(nombre='lineas_bajo_costo', valor=p['lineas_bajo_costo'], unidad='líneas', query_id=q.query_id,
                umbral='más de 0: requiere aprobación escrita de Gerencia General')]
    return _base(
        TipoAlerta.precio_fuera_lista, episodio,
        Entidad(tipo_entidad='sku', entidad_id=p['sku'], etiqueta=f"{p['sku']} · {p['linea']}"),
        titulo, 'alta' if p['lineas_bajo_costo'] or p['numero_vendedores'] >= 2 else 'media', 'bandeja',
        Impacto(monto_cop=p['fuga_mensual_cop'], tipo_impacto='en_riesgo', formula_id='fuga_precio_fuera_lista_7d_por_30',
                query_ids=[q.query_id], horizonte_dias=30, exposicion_id=episodio,
                supuestos=['Diferencia entre la lista con el descuento registrado y lo facturado, al ritmo de los últimos 7 días.',
                           'No es pérdida neta: no se sabe si esas ventas habrían ocurrido al precio de lista.']),
        Confianza(nivel='alta', naturaleza='regla_de_politica',
                  motivo='El precio facturado difiere de la lista vigente sin descuento registrado; si fue un precio '
                         'mal cargado o una negociación debe verificarse.'),
        metricas, consultas, politicas, snapshot, ahora, f"sku:{p['sku']}", 1, 'activo' if activo else 'en_observacion')


def _alerta_linea(snapshot, episodio: str, consultas, ahora) -> Alerta:
    clase = m.partes(episodio)[0]
    q = _q(consultas, 'kpi_margen_linea')
    k = _fila(q)
    linea = k['linea']
    if clase == 'linea':
        titulo = (f"El margen de {linea} cayó {_num(k['caida_pp'], 2)} puntos: {_num(k['margen_7d_pct'], 2)}% en 7 días "
                  f"frente a {_num(k['base_8_ventanas_pct'], 2)}% de las 8 semanas previas, sin una causa única detectada")
        severidad = 'alta' if k['margen_7d_pct'] < k['margen_minimo_pct'] else 'media'
        impacto = Impacto(monto_cop=k['margen_perdido_mes_cop'], tipo_impacto='en_riesgo',
                          formula_id='caida_pp_por_ventas_7d_por_30', query_ids=[q.query_id], horizonte_dias=30,
                          exposicion_id=f'margen:linea:{linea}',
                          supuestos=['Puntos perdidos aplicados a las ventas de los últimos 7 días, llevados a 30 días.'])
        confianza = Confianza(nivel='media', naturaleza='regla_metricas',
                              motivo='La caída cumple la regla de metricas.yaml; el puente contable no la atribuye a una causa detectada.')
        bandeja = 'bandeja'
    else:
        titulo = (f"El margen de {linea} en 28 días ({_num(k['margen_28d_pct'], 2)}%) está bajo el mínimo de "
                  f"{_num(k['margen_minimo_pct'], 0)}% sin una caída reciente")
        severidad, bandeja = 'baja', 'digest'
        impacto = Impacto(monto_cop=k['brecha_minimo_mes_cop'], tipo_impacto='en_riesgo',
                          formula_id='brecha_minimo_por_ventas_28d_por_30', query_ids=[q.query_id], horizonte_dias=30,
                          exposicion_id=f'margen:linea:{linea}',
                          supuestos=['Puntos que faltan para el mínimo de la línea sobre las ventas de 28 días, llevados a 30 días.'])
        confianza = Confianza(nivel='media', naturaleza='regla_de_politica',
                              motivo='Margen agregado de la línea frente al mínimo de OPE-POL-007; es estructural, no una caída nueva.')
    metricas = [Metrica(nombre='caida_pp', valor=k['caida_pp'] or 0, unidad='puntos', query_id=q.query_id,
                        umbral='más de 3 puntos frente al promedio de 8 semanas (metricas.yaml)'),
                Metrica(nombre='margen_7d_pct', valor=k['margen_7d_pct'], linea_base=k['base_8_ventanas_pct'],
                        unidad='%', query_id=q.query_id),
                Metrica(nombre='margen_28d_pct', valor=k['margen_28d_pct'], unidad='%', query_id=q.query_id,
                        umbral=f"mínimo {_num(k['margen_minimo_pct'], 0)}% (OPE-POL-007)")]
    return _base(TipoAlerta.margen_erosion, episodio, Entidad(tipo_entidad='linea', entidad_id=linea, etiqueta=f'Línea {linea}'),
                 titulo, severidad, bandeja, impacto, confianza, metricas, consultas,
                 [PoliticaRef(codigo='OPE-POL-007', seccion='Revisión de precios')], snapshot, ahora, f'linea:{linea}')


def _alerta_deriva(snapshot, episodio: str, consultas, ahora) -> Alerta:
    q = _q(consultas, 'deriva_costos_linea')
    filas = [dict(zip(q.columnas, f)) for f in q.filas]
    linea = filas[0]['linea']
    r = m.reglas(snapshot.corte)
    bajo_minimo = sum(f['margen_lista_pct'] < f['margen_minimo_pct'] for f in filas)
    monto = sum(f['margen_perdido_mes_cop'] for f in filas)
    titulo = (f"{len(filas)} SKU de {linea} acumulan alzas de costo de más de {_num(r.umbral_alza_pct, 0)}% desde su "
              f"última lista: revisar precios (OPE-POL-007)")
    if bajo_minimo:
        titulo += f"; {bajo_minimo} ya con la lista bajo el margen mínimo"
    return _base(
        TipoAlerta.margen_erosion, episodio, Entidad(tipo_entidad='linea', entidad_id=linea, etiqueta=f'Línea {linea}'),
        titulo, 'media' if bajo_minimo else 'baja', 'digest',
        Impacto(monto_cop=monto, tipo_impacto='recuperable', formula_id='deriva_costo_por_unidades_30d',
                query_ids=[q.query_id], horizonte_dias=30, exposicion_id=f'margen:linea:{linea}',
                supuestos=['Alza acumulada del costo por las unidades de los últimos 28 días llevadas a 30.',
                           'Lectura acumulada de la regla: costo vigente frente al costo del día de la última lista.']),
        Confianza(nivel='media', naturaleza='regla_de_politica',
                  motivo='La política no precisa si el 5% es un salto o un acumulado; esta revisión aplica la lectura acumulada.'),
        [Metrica(nombre='skus_con_deriva', valor=len(filas), unidad='SKU', query_id=q.query_id,
                 umbral=f'costo más de {_num(r.umbral_alza_pct, 0)}% sobre el de la última lista'),
         Metrica(nombre='skus_lista_bajo_minimo', valor=bajo_minimo, unidad='SKU', query_id=q.query_id)],
        consultas, [PoliticaRef(codigo='OPE-POL-007', seccion='Revisión de precios')], snapshot, ahora,
        f'linea:{linea}', len(filas))


def construir(snapshot, episodio: str, ahora=None) -> tuple[Alerta, list] | None:
    """Alerta y evidencia de un episodio al corte; None si la causa ya no tiene evidencia."""
    ahora = ahora or datetime.now(timezone.utc)
    clase, entidad, valor = m.partes(episodio)
    try:
        consultas = m.evidencia_episodio(snapshot, episodio)
    except ValueError:
        return None
    if clase == 'costo':
        e = next(x for x in m.alzas(snapshot) if x['proveedor_id'] == entidad and str(x['fecha_alza']) == valor)
        return _alerta_alza(snapshot, e, consultas, ahora), consultas
    if clase == 'precio':
        return _alerta_precio(snapshot, episodio, consultas, ahora), consultas
    if clase == 'deriva':
        return _alerta_deriva(snapshot, episodio, consultas, ahora), consultas
    return _alerta_linea(snapshot, episodio, consultas, ahora), consultas


def _registrado(almacen, tipo: str, **datos) -> bool:
    """Evento ya anotado desde el último reinicio: la bitácora persistente sobrevive a él."""
    for evento in reversed(almacen.bitacora):
        if evento.tipo == 'simulacion_reiniciada':
            return False
        if evento.tipo == tipo and all(evento.datos.get(k) == v for k, v in datos.items()):
            return True
    return False


def _guardar(almacen, alerta: Alerta, consultas) -> None:
    for q in consultas:
        almacen.consultas[q.query_id] = q
    almacen.alertas[alerta.alert_id] = alerta
    almacen.registrar('alerta_detectada', alerta.alert_id, {'tipo': str(alerta.tipo), 'episodio': alerta.episodio})


def _crear(almacen, snapshot, episodio: str, ahora, nuevas: list[str]) -> Alerta | None:
    ident = id_alerta(tipo_de(episodio), episodio)
    if ident in almacen.alertas:
        return almacen.alertas[ident]
    resultado = construir(snapshot, episodio, ahora)
    if resultado is None:
        return None
    alerta, consultas = resultado
    _guardar(almacen, alerta, consultas)
    nuevas.append(ident)
    return alerta


def _relacionar_precio(almacen, alerta: Alerta, patron: dict) -> None:
    """Las medidas a cada vendedor siguen en el control de descuentos; los expedientes se enlazan en ambos sentidos."""
    vendedores = set(patron['vendedores'].split(', '))
    for otra in almacen.alertas.values():
        if (otra.tipo == 'descuento_fuera_politica' and otra.entidad.entidad_id in vendedores
                and otra.fecha_simulada >= patron['desde']):
            if otra.alert_id not in alerta.relacionadas:
                alerta.relacionadas = sorted({*alerta.relacionadas, otra.alert_id})
            if alerta.alert_id not in otra.relacionadas:
                otra.relacionadas = sorted({*otra.relacionadas, alerta.alert_id})


def _observar(almacen, alerta: Alerta, titulo: str, evento: str, datos: dict) -> None:
    alerta.estado_episodio = 'en_observacion'
    alerta.titulo = titulo
    almacen.registrar(evento, alerta.alert_id, datos)


def barrer(almacen, snapshot) -> list[str]:
    control = m.control_margen(snapshot)
    if control is None:
        return []
    ahora = datetime.now(timezone.utc)
    nuevas: list[str] = []
    corte = snapshot.corte

    for e in control['revisiones']:
        episodio = m.episodio_alza(e['proveedor_id'], e['fecha_alza'])
        ident = id_alerta(TipoAlerta.margen_erosion, episodio)
        alerta = almacen.alertas.get(ident)
        if alerta is None:
            if e['estado'] != 'revisada':
                _crear(almacen, snapshot, episodio, ahora, nuevas)
            continue
        if alerta.estado_episodio != 'activo':
            continue
        if e['estado'] == 'revisada':
            _observar(almacen, alerta, titulo_alza(e), 'revision_precio_registrada',
                      {'proveedor_id': e['proveedor_id'], 'fecha_alza': str(e['fecha_alza']), 'skus': e['skus']})
        elif e['estado'] == 'vencida' and alerta.severidad != 'critica':
            alerta.severidad = 'critica'
            alerta.titulo = titulo_alza(e)
            almacen.registrar('plazo_revision_vencido', ident, {'proveedor_id': e['proveedor_id'],
                              'fecha_limite': str(e['fecha_limite']), 'skus': e['skus']})

    vistos = set()
    for p in control['precios_fuera_lista']:
        episodio = m.episodio_precio(p['sku'], p['precio_unitario_cop'])
        ident = id_alerta(TipoAlerta.precio_fuera_lista, episodio)
        vistos.add(ident)
        alerta = _crear(almacen, snapshot, episodio, ahora, nuevas)
        if alerta is None:
            continue
        if alerta.estado_episodio == 'en_observacion' and ident not in nuevas:
            alerta.estado_episodio = 'activo'
            almacen.registrar('precio_fuera_lista_reaparece', ident, {'sku': p['sku'], 'fecha': str(corte)})
        _relacionar_precio(almacen, alerta, p)
    for alerta in list(almacen.alertas.values()):
        if (alerta.tipo == 'precio_fuera_lista' and alerta.estado_episodio == 'activo' and alerta.alert_id not in vistos
                and (alerta.episodio or '').startswith('margen:precio:')):
            _observar(almacen, alerta, f'{alerta.entidad.entidad_id}: sin ventas fuera de lista en los últimos 7 días; '
                      'confirmar el cierre', 'precio_fuera_lista_sin_actividad', {'sku': alerta.entidad.entidad_id})

    for linea in control['lineas']:
        nombre = linea['linea']
        activa = next((a for a in almacen.alertas.values() if a.tipo == 'margen_erosion' and a.estado_episodio == 'activo'
                       and (a.episodio or '').startswith(f'margen:linea:{nombre}:')), None)
        if linea['estado'] == 'caida':
            causa = linea['explicada_por_episodio']
            if causa:
                principal = alerta_de_causa(causa)
                principal = principal if principal in almacen.alertas else None
                if not _registrado(almacen, 'margen_linea_explicada', linea=nombre, causa=principal or causa):
                    almacen.registrar('margen_linea_explicada', principal, {
                        'linea': nombre, 'causa': principal or causa, 'caida_pp': float(linea['caida_pp']),
                        'parte_explicada': float(linea['parte_explicada']), 'fecha': str(corte),
                        'causas': [{**c, 'alert_id': a if (a := alerta_de_causa(c['episodio'])) in almacen.alertas else None}
                                   for c in linea['causas_explicacion']]})
            elif activa is None:
                _crear(almacen, snapshot, m.episodio_linea(nombre, corte), ahora, nuevas)
            continue
        if activa is not None:
            _observar(almacen, activa, f'El margen de {nombre} ya no cumple la regla de caída; confirmar el cierre',
                      'margen_linea_normalizada', {'linea': nombre, 'fecha': str(corte)})
        if linea['estado'] == 'bajo_minimo' and not linea['explicada_por_episodio']:
            _mensual(almacen, snapshot, m.episodio_minimo(nombre, corte), ahora, nuevas)

    for nombre in sorted({d['linea'] for d in control['deriva']}):
        _mensual(almacen, snapshot, m.episodio_deriva(nombre, corte), ahora, nuevas)
    return nuevas


def _mensual(almacen, snapshot, episodio: str, ahora, nuevas: list[str]) -> None:
    """Revisión de Digest del mes; la del mes anterior de la misma línea queda cerrada y reemplazada."""
    ident = id_alerta(TipoAlerta.margen_erosion, episodio)
    if ident in almacen.alertas:
        return
    if _crear(almacen, snapshot, episodio, ahora, nuevas) is None:
        return
    prefijo = episodio.rsplit(':', 1)[0]+':'
    for alerta in almacen.alertas.values():
        if (alerta.alert_id != ident and (alerta.episodio or '').startswith(prefijo) and alerta.estado_episodio in ACTIVOS):
            alerta.estado_episodio = 'cerrado'
            alerta.cierre_motivo = f'Reemplazada por la revisión de {episodio.rsplit(":", 1)[1]}'
            alerta.cierre_fecha = snapshot.corte
