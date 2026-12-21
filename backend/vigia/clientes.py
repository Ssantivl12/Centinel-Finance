"""Detector comercial independiente. Correlacionar no fusiona expedientes ni riesgos."""
import hashlib
from datetime import datetime, timezone

from contratos.alerta import Alerta, CambioEstado, Confianza, Detector, Entidad, Impacto, Metrica
from datos.churn import ETIQUETAS, senales

CONSULTAS_CHURN=('actividad_cliente','exposicion_comercial','ventanas_churn','senales_churn','cohortes_churn')


def _deterioro(snapshot,cid,ahora):
    s=senales(snapshot,cid)
    if not s['numero_senales']:
        return None
    q=snapshot.consulta('senales_churn',cid); exposicion=snapshot.consulta('exposicion_comercial',cid)
    e=snapshot.exposicion(cid); episodio=f'cliente_deterioro:{cid}:{snapshot.corte}'
    ident=hashlib.sha256(episodio.encode()).hexdigest()[:12]
    descripcion=', '.join(ETIQUETAS[codigo] for codigo in s['senales'].split(', '))
    return Alerta(alert_id=f'F-{ident}',tipo='cliente_en_fuga',entidad=Entidad(
        tipo_entidad='cliente',entidad_id=cid,etiqueta=f'Cliente {cid}'),clave_causa=episodio,episodio=episodio,
        titulo=f"{cid}: revisar {descripcion}",
        severidad='baja',bandeja='digest',
        impacto=Impacto(monto_cop=e['exposicion_30d_cop'],tipo_impacto='en_riesgo',
            formula_id='ventas_90d_activas_por_30_sobre_90',query_ids=[exposicion.query_id],horizonte_dias=30,
            supuestos=[e['supuesto'],'Es volumen de referencia, no monto perdido por la caída parcial.'],
            exposicion_id=f'ventas:{cid}:30d'),
        confianza=Confianza(nivel='baja',naturaleza='regla_exploratoria',
            motivo='Deterioro observable con causa desconocida; umbrales pendientes de calibración.'),
        metricas=[Metrica(nombre='numero_senales',valor=s['numero_senales'],unidad='señales',query_id=q.query_id)],
        evidence_refs=[snapshot.consulta(n,cid).query_id for n in CONSULTAS_CHURN],
        detector=Detector(detector_id='deterioro_cliente',detector_version='2.0'),
        fecha_simulada=snapshot.corte,estado='nueva',historial_estados=[CambioEstado(estado='nueva',actor='vigia',en=ahora)],
        creada_en=ahora,data_version=snapshot.version)


def detectar(snapshot):
    ahora=datetime.now(timezone.utc)
    for cid in sorted(snapshot.clientes):
        a=snapshot.actividad(cid)
        if not a['incumple_regla_cadencia']:
            if parcial:=_deterioro(snapshot,cid,ahora):
                yield parcial
            continue
        regular=a['cv'] is not None and a['cv']<.5
        q=snapshot.consulta('actividad_cliente',cid); impacto=snapshot.consulta('exposicion_comercial',cid)
        e=snapshot.exposicion(cid); episodio=f"cliente_en_fuga:{cid}:{a['ultima_compra']}"
        ident=hashlib.sha256(episodio.encode()).hexdigest()[:12]
        yield Alerta(alert_id=f'F-{ident}',tipo='cliente_en_fuga',entidad=Entidad(
            tipo_entidad='cliente',entidad_id=cid,etiqueta=f'Cliente {cid}'),clave_causa=episodio,episodio=episodio,
            titulo=f"{cid} lleva {a['dias_sin_comprar']} días sin comprar; revisar su actividad comercial",
            severidad=('alta' if a['veces_intervalo']>6 else 'media') if regular else 'baja',
            bandeja='bandeja' if regular else 'digest',
            impacto=Impacto(monto_cop=e['exposicion_30d_cop'],tipo_impacto='en_riesgo',
                formula_id='ventas_90d_activas_por_30_sobre_90',query_ids=[impacto.query_id],horizonte_dias=30,
                supuestos=[e['supuesto']],exposicion_id=f'ventas:{cid}:30d'),
            confianza=Confianza(nivel='alta' if regular else 'baja',naturaleza='regularidad_estadistica',
                motivo='Ruptura de un patrón regular; no es probabilidad de abandono.' if regular else
                       'Compras irregulares: señal para revisión, no abandono confirmado.'),
            metricas=[Metrica(nombre=k,valor=a[k],unidad=u,umbral=t,query_id=q.query_id)
                      for k,u,t in [('dias_sin_comprar','días',None),('intervalo_prom_dias','días',None),
                                    ('cv','coeficiente','< 0,5 para bandeja'),('veces_intervalo','veces','> 3')] if a[k] is not None],
            evidence_refs=[snapshot.consulta(n,cid).query_id for n in CONSULTAS_CHURN],
            detector=Detector(detector_id='cadencia_cliente',detector_version='2.0'),
            fecha_simulada=snapshot.corte,estado='nueva',historial_estados=[CambioEstado(estado='nueva',actor='vigia',en=ahora)],
            creada_en=ahora,data_version=snapshot.version)


def relacionar(alerta,otras,snapshot):
    """Vínculos por entidad y período. Nunca evidencia de causa ni dependencia para detectar."""
    cid=alerta.entidad.entidad_id; cliente=snapshot.clientes[cid]
    skus={r['sku'] for r in snapshot.lineas_cliente[cid]}
    lineas={r['linea'] for r in snapshot.lineas_cliente[cid]}
    return sorted(a.alert_id for a in otras if a.alert_id!=alerta.alert_id
        and a.tipo!=alerta.tipo and a.fecha_simulada<=snapshot.corte
        and (snapshot.corte-a.fecha_simulada).days<=90
        and ((a.entidad.tipo_entidad=='cliente' and a.entidad.entidad_id==cid)
             or (a.entidad.tipo_entidad=='sku' and a.entidad.entidad_id in skus)
             or (a.entidad.tipo_entidad=='sku_bodega' and a.entidad.entidad_id.split(':')[0] in skus)
             or (a.entidad.tipo_entidad=='linea' and a.entidad.entidad_id in lineas)
             or (a.entidad.tipo_entidad=='vendedor' and a.entidad.entidad_id==cliente['vendedor_id'])))


def barrer(almacen,snapshot):
    nuevas=[]
    for a in list(almacen.alertas.values()):
        if a.tipo!='cliente_en_fuga' or not a.episodio or a.estado_episodio not in ('activo','en_observacion'): continue
        if a.episodio.startswith('cliente_deterioro:'): continue
        if a.entidad.entidad_id not in snapshot.clientes: continue
        ultima=snapshot.actividad(a.entidad.entidad_id)['ultima_compra']
        if ultima and str(ultima)>a.episodio.rsplit(':',1)[-1]:
            a.cerrada_por_recompra=True
            a.estado_episodio='recuperado'
            a.cierre_fecha=snapshot.corte
            a.cierre_motivo='Recompra observada; no demuestra recuperación sostenida ni efecto causal.'
            q=snapshot.consulta('actividad_cliente',a.entidad.entidad_id)
            almacen.consultas[q.query_id]=q; a.cierre_query_ids=[q.query_id]
            almacen.registrar('recompra_observada',a.alert_id,{'fecha':str(ultima),'atribuible_a_accion':False})
    for a in almacen.alertas.values():
        if a.tipo=='cliente_en_fuga' and a.episodio and a.episodio.startswith('cliente_deterioro:') and a.estado_episodio in ('activo','en_observacion'):
            s=senales(snapshot,a.entidad.entidad_id)
            estado='en_observacion' if not s['numero_senales'] else 'activo'
            if estado != a.estado_episodio:
                a.estado_episodio=estado
                almacen.registrar('episodio_observado',a.alert_id,{'estado':estado,'corte':str(snapshot.corte)})
    for a in detectar(snapshot):
        activa=next((prev for prev in almacen.alertas.values()
            if prev.tipo==a.tipo and prev.entidad.entidad_id==a.entidad.entidad_id
            and prev.episodio and prev.episodio.startswith('cliente_deterioro:')
            and a.episodio.startswith('cliente_deterioro:')
            and prev.estado_episodio in ('activo','en_observacion')),None)
        if activa:
            a.alert_id=activa.alert_id; a.episodio=activa.episodio; a.clave_causa=activa.clave_causa
        for q in (snapshot.consulta(n,a.entidad.entidad_id) for n in CONSULTAS_CHURN):
            almacen.consultas[q.query_id]=q
        a.relacionadas=relacionar(a,almacen.alertas.values(),snapshot)
        anterior=almacen.alertas.get(a.alert_id)
        if anterior:
            anterior.relacionadas=a.relacionadas
            if anterior.estado=='nueva':
                a.historial_estados=anterior.historial_estados; a.creada_en=anterior.creada_en
                a.estado_episodio=anterior.estado_episodio
                almacen.alertas[a.alert_id]=a
        else:
            almacen.alertas[a.alert_id]=a; nuevas.append(a.alert_id)
            almacen.registrar('alerta_detectada',a.alert_id,{'tipo':str(a.tipo),'episodio':a.episodio})
    return nuevas
