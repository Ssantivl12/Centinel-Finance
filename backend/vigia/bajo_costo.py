"""Notificación inmediata de ventas bajo costo: una alerta por vendedor mientras dure el episodio.

No es un flujo de decisión con agentes: avisa al gerente el mismo día, con un mini informe (plantilla al
instante; Claude lo redacta después si está configurado). Toda pérdida llega a la Bandeja.
"""
import hashlib
import json
from datetime import date, datetime, timezone

from agentes.acciones import filas
from agentes.informe import plantilla
from contratos.alerta import (Alerta, CambioEstado, Confianza, Detector, Entidad, Impacto, Metrica, PoliticaRef,
                              TipoAlerta)
from datos import bajo_costo as b

DETECTOR = Detector(detector_id='ventas_bajo_costo', detector_version='1.1')


def id_alerta(episodio: str) -> str:
    return f"BC-{hashlib.sha256(episodio.encode()).hexdigest()[:12]}"


def _pesos(v) -> str:
    return '$ ' + f'{v:,.0f}'.replace(',', '.')


def _dia(v) -> str:
    return f'{date.fromisoformat(str(v)[:10]):%d/%m}'


def _relacionadas(almacen, vendedor: str, consultas) -> list[str]:
    """Expedientes de la misma causa: descuentos del vendedor, precio fuera de lista o alza de costo de esos SKU."""
    lineas = filas(next(q for q in consultas if q.nombre == 'ventas_bajo_costo_dia'))
    skus = {x['sku'] for x in lineas}
    resultado = set()
    for a in almacen.alertas.values():
        if a.tipo == 'descuento_fuera_politica' and a.entidad.entidad_id == vendedor:
            resultado.add(a.alert_id)
        elif a.tipo == 'precio_fuera_lista' and a.entidad.entidad_id in skus:
            resultado.add(a.alert_id)
        elif a.tipo == 'margen_erosion' and a.entidad.tipo_entidad == 'proveedor' and a.estado_episodio == 'activo':
            consultas_alza = [almacen.consultas[q] for q in a.evidence_refs if q in almacen.consultas]
            revision = next((q for q in consultas_alza if q.nombre == 'revision_precio_proveedor'), None)
            if revision and skus & {f['sku'] for f in filas(revision)}:
                resultado.add(a.alert_id)
    return sorted(resultado)


def construir(snapshot, vendedor: str, desde: date, ahora=None) -> tuple[Alerta, list]:
    consultas = b.hechos(snapshot, vendedor, desde)
    ahora = ahora or datetime.now(timezone.utc)
    resumen = consultas[0]
    r = filas(resumen)[0]
    lineas = f"{r['lineas_dia']} línea" if r['lineas_dia'] == 1 else f"{r['lineas_dia']} líneas"
    titulo = f"{vendedor} vendió bajo costo el {_dia(r['fecha'])}: {lineas}, pérdida de {_pesos(r['perdida_dia_cop'])}"
    if r['dias_con_perdida'] > 1:
        titulo += f"; acumula {_pesos(r['perdida_episodio_cop'])} desde el {_dia(r['episodio_desde'])}"
    if r['causa_principal'] == 'lista_no_cubre_costo':
        titulo += ' (la lista no cubre el costo)'
    politicas = [PoliticaRef(codigo='COM-POL-002', seccion='Prohibiciones')] if r['politica_vigente'] else []
    if r['causa_principal'] == 'descuento_sobre_tope':
        politicas.append(PoliticaRef(codigo='COM-POL-002', seccion='Topes de descuento por segmento'))
    if r['politica_vigente'] and r['causa_principal'] in ('lista_no_cubre_costo', 'precio_fuera_de_lista'):
        politicas.append(PoliticaRef(codigo='OPE-POL-007', seccion='Objetivo'))
    severidad = 'alta' if r['gravedad'] in ('alta', 'media') else 'media'
    episodio = b.episodio(vendedor, desde)
    alerta = Alerta(
        alert_id=id_alerta(episodio), tipo=TipoAlerta.venta_bajo_costo,
        entidad=Entidad(tipo_entidad='vendedor', entidad_id=vendedor, etiqueta=f"Vendedor {vendedor}" +
                        (f" · {r['region']}" if r['region'] else '')),
        clave_causa=f'vendedor:{vendedor}', episodio=episodio, titulo=titulo, severidad=severidad,
        bandeja='bandeja',
        impacto=Impacto(monto_cop=r['perdida_episodio_cop'], tipo_impacto='perdida_realizada', formula_id='perdida_ventas_bajo_costo',
                        query_ids=[resumen.query_id], exposicion_id=episodio,
                        supuestos=['Pérdida ya facturada: margen negativo de las líneas vendidas bajo el costo del proveedor.',
                                   'No se asume recuperación; requeriría renegociar o emitir notas.']),
        confianza=Confianza(nivel='alta', naturaleza='calculo_contable',
                            motivo='Valor neto facturado menor que cantidad por costo unitario; causa sujeta a revisión.'),
        metricas=[Metrica(nombre='perdida_dia_cop', valor=r['perdida_dia_cop'], unidad='COP', query_id=resumen.query_id),
                  Metrica(nombre='perdida_episodio_cop', valor=r['perdida_episodio_cop'], unidad='COP', query_id=resumen.query_id),
                  *([Metrica(nombre='perdida_episodio_pct_margen_30d', valor=r['perdida_episodio_pct_margen_30d'], unidad='%',
                          query_id=resumen.query_id, umbral='1% media, 5% alta, frente al margen de 30 días del vendedor'),
                     ] if r['perdida_episodio_pct_margen_30d'] is not None else []),
                  Metrica(nombre='margen_30d_cop', valor=r['margen_30d_cop'], unidad='COP', query_id=resumen.query_id)],
        evidence_refs=[q.query_id for q in consultas], politica_refs=politicas, detector=DETECTOR,
        fecha_simulada=snapshot.corte, estado='nueva', historial_estados=[CambioEstado(estado='nueva', actor='vigia', en=ahora)],
        creada_en=ahora, data_version=snapshot.version,
        informe=plantilla({q.query_id: q for q in consultas}))
    return alerta, consultas


def _notificar(almacen, alerta: Alerta, r: dict) -> None:
    datos = {'vendedor_id': r['vendedor_id'], 'fecha': str(r['fecha']), 'lineas': r['lineas_dia'],
             'perdida_dia_cop': r['perdida_dia_cop'], 'perdida_episodio_cop': r['perdida_episodio_cop'],
             'gravedad': r['gravedad'], 'causa': r['causa_principal']}
    almacen.registrar('notificacion_gerente', alerta.alert_id, datos)
    almacen.publicar('notificacion', {'alert_id': alerta.alert_id, 'titulo': alerta.titulo, 'bandeja': str(alerta.bandeja), **datos})


def barrer(almacen, snapshot) -> list[str]:
    hoy = b.ventas_del_dia(snapshot)
    nuevas: list[str] = []
    ahora = datetime.now(timezone.utc)
    for vendedor in sorted(hoy.vendedor_id.dropna().unique()):
        anteriores = [a for a in almacen.alertas.values() if a.tipo == 'venta_bajo_costo'
                      and a.entidad.entidad_id == vendedor]
        ultima = max(anteriores, key=lambda a: (a.fecha_simulada, a.creada_en), default=None)
        activa = ultima if ultima and (ultima.estado_episodio == 'activo' or ultima.fecha_simulada == snapshot.corte) else None
        desde = b.partes(activa.episodio)[1] if activa else snapshot.corte
        alerta, consultas = construir(snapshot, vendedor, desde, ahora)
        if activa is not None and activa.fecha_simulada == snapshot.corte:
            previa = next((almacen.consultas[q] for q in activa.evidence_refs if q in almacen.consultas
                           and almacen.consultas[q].nombre == 'ventas_bajo_costo_dia'), None)
            actual = next(q for q in consultas if q.nombre == 'ventas_bajo_costo_dia')
            canon = lambda q: sorted(json.dumps(f, sort_keys=True, default=str) for f in filas(q))
            if previa and canon(previa) == canon(actual):
                continue
        for q in consultas:
            almacen.consultas[q.query_id] = q
        alerta.relacionadas = _relacionadas(almacen, vendedor, consultas)
        if activa is None:
            almacen.alertas[alerta.alert_id] = alerta
            almacen.registrar('alerta_detectada', alerta.alert_id, {'tipo': str(alerta.tipo), 'episodio': alerta.episodio})
            nuevas.append(alerta.alert_id)
        else:
            for campo in ('titulo', 'severidad', 'bandeja', 'impacto', 'metricas', 'evidence_refs', 'politica_refs',
                          'relacionadas', 'fecha_simulada', 'data_version', 'informe'):
                setattr(activa, campo, getattr(alerta, campo))
            if activa.estado_episodio == 'cerrado':
                almacen.registrar('notificacion_reabierta', activa.alert_id, {'motivo': 'Nuevas ventas o corrección del día'})
            activa.estado_episodio = 'activo'
            activa.cierre_fecha = activa.cierre_motivo = None
            activa.cierre_query_ids = []
            alerta = activa
        _notificar(almacen, alerta, filas(consultas[0])[0])
    for alerta in almacen.alertas.values():
        if alerta.tipo == 'venta_bajo_costo' and alerta.estado_episodio == 'activo':
            ultima = b.ultima_venta_bajo_costo(snapshot, alerta.entidad.entidad_id)
            if ultima is None or (snapshot.corte-ultima).days >= b.DIAS_CIERRE:
                alerta.estado_episodio = 'en_observacion'
                almacen.registrar('ventas_bajo_costo_cesaron', alerta.alert_id,
                                  {'ultima_venta': str(ultima), 'fecha': str(snapshot.corte)})
    return nuevas
