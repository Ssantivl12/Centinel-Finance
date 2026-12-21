"""Detector de quiebre de stock: una alerta por SKU y bodega mientras dure el episodio de abastecimiento.

OPE-POL-007 decide qué se vigila (cobertura mínima por clase, caso crítico, orden retrasada). La proyección
del stock contra la próxima llegada confiable separa el peligro real del mínimo incumplido que una entrega
ya programada resuelve. JEV valida después el peligro y evalúa las opciones dentro del grafo de agentes.
"""
import hashlib
from datetime import date, datetime, timezone

from contratos.alerta import (Alerta, CambioEstado, Confianza, Detector, Entidad, Impacto, Metrica, PoliticaRef,
                              TipoAlerta)
from datos import quiebre as q

DETECTOR = Detector(detector_id='control_abastecimiento', detector_version='1.0')
SEVERIDAD = {'critico': 'critica', 'en_peligro': 'alta', 'oc_retrasada': 'media', 'bajo_minimo': 'baja'}
BODEGA = {'BOD-MDE': 'Medellín', 'BOD-BOG': 'Bogotá'}


def id_alerta(episodio: str) -> str:
    return f"QS-{hashlib.sha256(episodio.encode()).hexdigest()[:12]}"


def _dia(valor) -> str:
    return f'{date.fromisoformat(str(valor)[:10]):%d/%m}'


def _num(valor, decimales=1) -> str:
    return f'{valor:,.{decimales}f}'.replace(',', '_').replace('.', ',').replace('_', '.')


def bandeja_de(fila: dict, decidible: bool = False) -> str:
    """Bandeja del gerente si el proveedor incumple (orden vencida), si el caso es crítico, o si un SKU clase A
    va a quebrar y alguna opción de reposición lo evita o lo acorta. El resto es aviso operativo en el Digest:
    mínimo incumplido con entrega a tiempo (clase A: expeditar; clase B: punto de reorden) o un hueco que
    ninguna opción alcanza a cubrir antes de la entrega ya programada."""
    if fila['estado'] in ('critico', 'oc_retrasada') or fila['ocs_vencidas']:
        return 'bandeja'
    if fila['estado'] == 'en_peligro' and fila['clase_abc'] == 'A' and decidible:
        return 'bandeja'
    return 'digest'


def decidible(snapshot, datos, fila: dict) -> bool:
    """Alguna opción de reposición llega antes del quiebre o reduce los días sin stock."""
    if fila['estado'] != 'en_peligro' or fila['clase_abc'] != 'A':
        return False
    opciones = q.opciones(snapshot, datos, fila, q.proveedores_linea(snapshot, datos, fila))
    return q.salvable(fila, opciones) in ('salvable', 'parcialmente_salvable')


def titulo(f: dict) -> str:
    base = f"{f['sku']} en {BODEGA.get(f['bodega_id'], f['bodega_id'])}"
    llegada = f"la próxima entrega llega el {_dia(f['proxima_llegada'])}" if f['proxima_llegada'] else 'no hay otra entrega programada'
    if f['estado'] == 'critico':
        return (f"{base}: cobertura de {_num(f['cobertura_dias'])} días con {f['pendientes_despacho_unidades']} unidades "
                f"pendientes de despacho; caso crítico de OPE-POL-007")
    if f['estado'] == 'en_peligro' and f['oc_vencida']:
        return (f"{base}: la OC {f['oc_vencida']} de {f['oc_vencida_proveedor']} venció el {_dia(f['oc_vencida_fecha_esperada'])}; "
                f"el stock alcanza hasta el {_dia(f['fecha_quiebre_estimada'])} y {llegada}")
    if f['estado'] == 'en_peligro':
        return (f"{base}: cobertura de {_num(f['cobertura_dias'])} días (mínimo {f['cobertura_minima_dias']}); el stock "
                f"alcanza hasta el {_dia(f['fecha_quiebre_estimada'])} y {llegada}")
    if f['estado'] == 'oc_retrasada':
        return (f"{base}: la OC {f['oc_vencida']} de {f['oc_vencida_proveedor']} venció el {_dia(f['oc_vencida_fecha_esperada'])}; "
                f"el stock cubre hasta la entrega del {_dia(f['proxima_llegada'])}" if f['proxima_llegada'] else
                f"{base}: la OC {f['oc_vencida']} de {f['oc_vencida_proveedor']} venció el {_dia(f['oc_vencida_fecha_esperada'])}")
    return (f"{base}: cobertura de {_num(f['cobertura_dias'])} días bajo el mínimo de {f['cobertura_minima_dias']} "
            f"(clase {f['clase_abc']}); {llegada} antes del quiebre")


def construir(snapshot, datos, modelo, episodio: str, control: dict | None = None, ahora=None) -> tuple[Alerta, list] | None:
    """Alerta y evidencia de un episodio al corte; None si el SKU ya no está fuera de lo normal."""
    sku, bodega, _ = q.partes(episodio)
    try:
        consultas = q.evidencia_sku(snapshot, datos, modelo, sku, bodega, control)
    except ValueError:
        return None
    ahora = ahora or datetime.now(timezone.utc)
    resumen = next(c for c in consultas if c.nombre == 'abastecimiento_sku')
    f = dict(zip(resumen.columnas, resumen.filas[0]))
    politicas = [PoliticaRef(codigo='OPE-POL-007', seccion='Cobertura mínima')]
    if f['ocs_vencidas']:
        politicas.append(PoliticaRef(codigo='OPE-POL-007', seccion='Proveedores'))
    metricas = [Metrica(nombre='cobertura_dias', valor=f['cobertura_dias'] or 0, unidad='días', query_id=resumen.query_id,
                        umbral=f"mínimo {f['cobertura_minima_dias']} días para clase {f['clase_abc']} (OPE-POL-007)"),
                Metrica(nombre='dias_sin_stock_sin_accion', valor=f['dias_sin_stock_sin_accion'], unidad='días',
                        query_id=resumen.query_id, umbral=f"en los próximos {f['horizonte_dias']} días"),
                Metrica(nombre='ocs_vencidas', valor=f['ocs_vencidas'], unidad='órdenes', query_id=resumen.query_id,
                        umbral='más de 0: contactar al proveedor el mismo día (OPE-POL-007)')]
    if f['dias_hasta_quiebre'] is not None:
        metricas.insert(1, Metrica(nombre='dias_hasta_quiebre', valor=f['dias_hasta_quiebre'], unidad='días',
                                   query_id=resumen.query_id))
    alerta = Alerta(
        alert_id=id_alerta(episodio), tipo=TipoAlerta.quiebre_stock,
        entidad=Entidad(tipo_entidad='sku_bodega', entidad_id=f"{sku}:{bodega}",
                        etiqueta=f"{sku} · {BODEGA.get(bodega, bodega)} · {f['linea']} clase {f['clase_abc']}"),
        clave_causa=f"sku_bodega:{sku}:{bodega}", episodio=episodio, titulo=titulo(f), severidad=SEVERIDAD[f['estado']],
        bandeja=bandeja_de(f, f['salvable'] in ('salvable', 'parcialmente_salvable')),
        impacto=Impacto(monto_cop=f['ventas_en_riesgo_cop'] or None, tipo_impacto='en_riesgo',
                        formula_id='dias_sin_stock_por_demanda_proyectada_por_precio_neto', query_ids=[resumen.query_id],
                        horizonte_dias=f['horizonte_dias'], exposicion_id=f'quiebre:{sku}:{bodega}',
                        supuestos=['Ventas de los días sin existencias dentro del horizonte, con la demanda proyectada y el '
                                   'precio neto de 28 días.', 'Una orden vencida no cuenta como suministro hasta que se confirme.']),
        confianza=Confianza(nivel='alta' if f['ocs_vencidas'] or f['estado'] == 'critico' else 'media',
                            naturaleza='regla_de_politica',
                            motivo='Cobertura y orden vencida son hechos al corte; la fecha de quiebre depende de la demanda proyectada.'),
        metricas=metricas, evidence_refs=[c.query_id for c in consultas], politica_refs=politicas, detector=DETECTOR,
        fecha_simulada=snapshot.corte, estado='nueva', historial_estados=[CambioEstado(estado='nueva', actor='vigia', en=ahora)],
        creada_en=ahora, data_version=snapshot.version)
    return alerta, consultas


def cargar_inventario(corte):
    """Datos de inventario y modelo vigente al corte; sin kit configurado el control no corre."""
    from inventario.servicio import cargar_modelo, datos_al_corte
    try:
        modelo = cargar_modelo(corte)
    except (FileNotFoundError, ValueError):
        modelo = None
    try:
        datos = datos_al_corte(corte, modelo.metadata['objetivo'] if modelo else 'pedidos')
    except FileNotFoundError:
        return None, None
    return datos, modelo


def barrer(almacen, snapshot, datos=None, modelo=None) -> list[str]:
    if datos is None:
        datos, modelo = cargar_inventario(snapshot.corte)
        if datos is None:
            return []
    control = q.control_abastecimiento(snapshot, datos, modelo)
    if control is None:
        return []
    ahora = datetime.now(timezone.utc)
    nuevas: list[str] = []
    vistos = set()
    for f in control['filas']:
        clave = f"{f['sku']}:{f['bodega_id']}"
        if f['clase_abc'] == 'C' and f['estado'] in ('bajo_minimo', 'en_peligro') and not f['ocs_vencidas']:
            continue
        vistos.add(clave)
        activa = next((a for a in almacen.alertas.values() if a.tipo == 'quiebre_stock' and a.estado_episodio == 'activo'
                       and a.entidad.entidad_id == clave), None)
        if activa is None:
            resultado = construir(snapshot, datos, modelo, q.episodio(f['sku'], f['bodega_id'], snapshot.corte), control, ahora)
            if resultado:
                alerta, consultas = resultado
                for c in consultas:
                    almacen.consultas[c.query_id] = c
                almacen.alertas[alerta.alert_id] = alerta
                almacen.registrar('alerta_detectada', alerta.alert_id, {'tipo': str(alerta.tipo), 'episodio': alerta.episodio,
                                                                        'estado_abastecimiento': f['estado']})
                nuevas.append(alerta.alert_id)
            continue
        severidad, bandeja = SEVERIDAD[f['estado']], bandeja_de(f, decidible(snapshot, datos, f))
        if activa.severidad != severidad or activa.bandeja != bandeja:
            almacen.registrar('estado_abastecimiento_cambio', activa.alert_id, {
                'desde': str(activa.severidad), 'hacia': severidad, 'estado': f['estado'], 'fecha': str(snapshot.corte)})
            subio_a_bandeja = activa.bandeja == 'digest' and bandeja == 'bandeja' and activa.estado == 'nueva'
            activa.severidad, activa.titulo, activa.bandeja = severidad, titulo(f), bandeja
            if subio_a_bandeja:
                nuevas.append(activa.alert_id)
    for alerta in almacen.alertas.values():
        if alerta.tipo == 'quiebre_stock' and alerta.estado_episodio == 'activo' and alerta.entidad.entidad_id not in vistos:
            alerta.estado_episodio = 'en_observacion'
            alerta.titulo = f"{alerta.entidad.entidad_id.replace(':', ' en ')}: cobertura y entregas normalizadas; confirmar el cierre"
            almacen.registrar('abastecimiento_normalizado', alerta.alert_id, {'fecha': str(snapshot.corte)})
    return nuevas
