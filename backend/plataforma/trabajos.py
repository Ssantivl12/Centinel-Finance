"""Cola durable para la demo; lease y ejecución idempotente sobreviven al reinicio."""
import logging
from datetime import datetime, timedelta, timezone

from contratos.paquete import DecisionHumana
from contratos.alerta import EstadoAlerta

log=logging.getLogger(__name__)


def procesar_uno(almacen,orquestador):
    ahora=datetime.now(timezone.utc)
    with almacen.transaccion():
        trabajo=next((t for t in almacen.trabajos.values() if (orquestador is not None or t['tipo']=='informar')
                     and (t['estado']=='pendiente' or
                     (t['estado']=='ejecutando' and datetime.fromisoformat(t['lease_hasta'])<ahora))),None)
        if trabajo is None: return False
        if trabajo['intentos']>=3:
            aid = trabajo['alert_id']
            alerta = almacen.alertas[aid]
            if ((trabajo['tipo'] == 'analizar' and alerta.estado == 'propuesta') or
                    (trabajo['tipo'] == 'reanudar' and alerta.estado == 'ejecutada')):
                trabajo['estado'] = 'completado'
                return True
            trabajo['estado'] = 'error'
            almacen.registrar('trabajo_agotado', aid, {'id': trabajo['id'], 'tipo': trabajo['tipo']})
            if ((trabajo['tipo'] == 'analizar' and alerta.estado == 'en_analisis') or
                    (trabajo['tipo'] == 'reanudar' and alerta.estado == 'aprobada')):
                almacen.hilos.pop(aid, None)
                almacen.cambiar_estado(aid, EstadoAlerta.error, 'trabajos')
            return True
        trabajo['estado']='ejecutando'; trabajo['intentos']+=1
        trabajo['lease_hasta']=(ahora+timedelta(minutes=15)).isoformat()
        ident=trabajo['id']; aid=trabajo['alert_id']; tipo=trabajo['tipo']; datos=trabajo['datos']
    try:
        if tipo=='informar':
            from agentes.informe import informar
            informar(almacen, aid)
        elif tipo=='analizar':
            if almacen.alertas[aid].estado in ('en_analisis','error'):
                orquestador.analizar(aid)
        else:
            if almacen.alertas[aid].estado in ('aprobada','rechazada'):
                orquestador.reanudar(aid,DecisionHumana.model_validate(datos))
        with almacen.transaccion():
            almacen.trabajos[ident]['estado']='error' if almacen.alertas[aid].estado=='error' else 'completado'
    except Exception:
        log.exception('Trabajo fallido: %s',ident)
        with almacen.transaccion():
            almacen.trabajos[ident]['estado']='pendiente'
    return True
