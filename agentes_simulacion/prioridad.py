"""Reglas de seguimiento sobre el flujo público, sin consultar incidentes sembrados."""

from collections import defaultdict
from datetime import timedelta


CRITERIOS = {
    "fuga": "En el corte diario, la pausa debe durar al menos cuatro días y superar en un 50 % el mayor intervalo reciente del cliente.",
    "mora": "En el corte diario, la factura lleva al menos 24 h vencida y sigue sin aviso de pago ni verificación. Un cambio de tramo entra directamente.",
    "stock": "Una recepción parcial entra de inmediato. Una orden vencida entra al corte diario si sigue pendiente al menos 24 h después.",
    "descuentos": "Cada oferta externa sin autorización requiere revisión inmediata.",
    "margen": "Cada factura que confirma el costo actualizado antes de revisar la lista requiere revisión.",
    "bajo-costo": "Toda pérdida facturada pasa a revisión, aunque no exista una perturbación sembrada.",
}


def priorizar(fuente, casos):
    """Registra cuándo se escaló cada señal, aunque más tarde se cierre.

    El orden de los hechos gobierna el recorrido. Un corte posterior nunca se
    incorpora al expediente ni a la decisión tomada en la señal inicial.
    """
    por_orden = defaultdict(list)
    for caso in casos:
        por_orden[caso.disparador.orden].append(caso)
    pendientes = {}
    avisos = set()
    prioridades = {}
    for hecho in fuente.hechos:
        tipo, entidad = hecho.tipo, hecho.entidad
        if tipo == "solicitud_recibida":
            pendientes.pop(("fuga", hecho.datos["cliente"]), None)
        elif tipo in ("pago_informado", "pago_verificado"):
            avisos.add(entidad)
            pendientes.pop(("mora", entidad), None)
        elif tipo == "recepcion_registrada":
            pendientes.pop(("stock", entidad), None)

        for caso in por_orden.get(hecho.orden, ()):
            clave = (caso.flujo, caso.entidad)
            if caso.senal == "silencio":
                fechas = caso.historial
                mayor = max(b - a for a, b in zip(fechas, fechas[1:]))
                pendientes[clave] = (caso, fechas[-1] + max(timedelta(days=4), mayor * 1.5))
            elif caso.senal == "vencimiento":
                if entidad not in avisos:
                    pendientes[clave] = (caso, hecho.disponible + timedelta(hours=24))
            elif caso.senal == "orden_vencida":
                pendientes[clave] = (caso, hecho.disponible + timedelta(days=1))
            elif caso.senal in {"enviada", "tramo", "recepcion_parcial", "costo_en_venta", "perdida"}:
                prioridades[caso.id] = hecho

        if tipo == "corte_operativo":
            for clave, (caso, limite) in list(pendientes.items()):
                if hecho.disponible >= limite:
                    prioridades[caso.id] = hecho
                    del pendientes[clave]
    return prioridades
