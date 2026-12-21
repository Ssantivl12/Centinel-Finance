"""Detector FIN-POL-004 sobre el snapshot del kit (CSV), para la evaluación fuera de línea (herramientas/evaluar_kit.py).

La API usa el Vigía SQL de vigia/mora.py; este no corre en el barrido en vivo para no duplicar alertas de mora.
"""
import hashlib
from datetime import datetime, timezone
from types import SimpleNamespace

from contratos.alerta import Alerta, CambioEstado, Confianza, Detector, Entidad, Impacto, Metrica
from datos.mora import consultas, metricas


def detectar(s):
    for cid in sorted(s.clientes):
        m = metricas(s, cid)
        if not any(m[k] for k in ('alerta_vencimiento', 'alerta_cupo', 'alerta_deterioro')):
            continue
        qs = consultas(s, SimpleNamespace(entidad=SimpleNamespace(entidad_id=cid)))
        q = qs[-1]; ahora = datetime.now(timezone.utc)
        episodio = f'mora:{cid}:{s.corte}'
        yield Alerta(alert_id='M-'+hashlib.sha256(episodio.encode()).hexdigest()[:12],
            tipo='mora_creciente', entidad=Entidad(tipo_entidad='cliente', entidad_id=cid, etiqueta=f'Cliente {cid}'),
            clave_causa=episodio, episodio=episodio, titulo=f'{cid}: revisar vencimientos, cupo o deterioro del pago',
            severidad='alta' if m['max_dias_vencido'] > 60 else 'media', bandeja='bandeja',
            impacto=Impacto(monto_cop=round(m['saldo_abierto_cop']), tipo_impacto='en_riesgo',
                formula_id='saldo_abierto', query_ids=[qs[2].query_id], exposicion_id=f'cartera:{cid}',
                supuestos=['Saldo expuesto; no es pérdida ni recuperación atribuible.']),
            confianza=Confianza(nivel='alta', naturaleza='regla_oficial', motivo='Incumplimiento observable, no probabilidad de impago.'),
            metricas=[Metrica(nombre=k, valor=float(m[k]), unidad=u, query_id=q.query_id) for k,u in
                [('max_dias_vencido','días'),('saldo_abierto_cop','COP'),('cupo_cop','COP')]] +
                ([Metrica(nombre='aumento_pct',valor=m['aumento_pct'],unidad='%',query_id=q.query_id)] if m['aumento_pct'] is not None else []),
            evidence_refs=[x.query_id for x in qs], detector=Detector(detector_id='mora_cliente',detector_version='1.0'),
            fecha_simulada=s.corte, data_version=s.version, estado='nueva', creada_en=ahora,
            historial_estados=[CambioEstado(estado='nueva',actor='vigia',en=ahora)])


def barrer(almacen, snapshot):
    nuevas = []; detectadas = list(detectar(snapshot)); afectados = {a.entidad.entidad_id for a in detectadas}
    for previa in almacen.alertas.values():
        if previa.tipo=='mora_creciente' and previa.estado_episodio=='activo' and previa.entidad.entidad_id not in afectados:
            previa.estado_episodio='en_observacion'
    for a in detectadas:
        if a.alert_id in almacen.alertas and almacen.alertas[a.alert_id].estado_episodio == 'cerrado':
            continue
        previa = next((p for p in almacen.alertas.values() if p.tipo==a.tipo and p.entidad==a.entidad
                       and p.estado_episodio in ('activo','en_observacion')),None)
        if previa:
            a.alert_id=previa.alert_id; a.episodio=previa.episodio; a.clave_causa=previa.clave_causa
            previa.estado_episodio='activo'
        for q in consultas(snapshot,a): almacen.consultas[q.query_id]=q
        if not previa:
            almacen.alertas[a.alert_id]=a; nuevas.append(a.alert_id)
            almacen.registrar('alerta_detectada',a.alert_id,{'tipo':str(a.tipo),'episodio':a.episodio})
        elif previa.estado=='nueva':
            a.historial_estados=previa.historial_estados; a.creada_en=previa.creada_en
            almacen.alertas[a.alert_id]=a
    return nuevas
