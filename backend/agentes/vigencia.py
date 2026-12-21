"""Una sola comprobación de contexto para decisión y materialización del plan."""
import hashlib
import json
from dataclasses import replace

from agentes.ejecutor import AccionNoPermitida
from agentes.escenarios import ESCENARIOS, bases_cartera
from agentes.politicas import vigentes


def usa_sql(alerta, evidencia):
    return ESCENARIOS[alerta.tipo].prefiere_sql and getattr(evidencia, "respaldo", None) is not None


def huella_cartera(consultas):
    campos = {"nombre", "parametros", "fecha_corte", "columnas", "filas", "recortado", "sql_hash"}
    nombres = {"deteccion_mora", "tendencia_dias_pago", "antiguedad_cartera", "exposicion_cliente"}
    datos = {q.nombre: q.model_dump(mode="json", include=campos) for q in consultas if q.nombre in nombres}
    if set(datos) != nombres:
        raise AccionNoPermitida("Falta evidencia financiera. Vuelva a analizar.")
    return "sql:" + hashlib.sha256(json.dumps(datos, sort_keys=True).encode()).hexdigest()


def validar_contexto(alerta, paquete, decision, fecha, evidencia):
    if decision.version_paquete != paquete.version_paquete:
        raise AccionNoPermitida("Revise la versión vigente de la propuesta")
    if alerta.estado_episodio not in ("activo", "en_observacion") or paquete.fecha_corte != fecha:
        raise AccionNoPermitida("El contexto cambió. Vuelva a analizar antes de aprobar.")
    escenario = ESCENARIOS[alerta.tipo]
    politica = {(p.chunk_id, p.huella) for p in vigentes(escenario.politicas, fecha)}
    if not politica or politica != {(p.chunk_id, p.documento_hash) for p in paquete.politica_aplicable}:
        raise AccionNoPermitida("Revise la vigencia de las políticas antes de aprobar")
    if usa_sql(alerta, evidencia):
        consultas = evidencia.respaldo(alerta, replace(escenario, consultas=bases_cartera))
        version = huella_cartera(consultas)
    else:
        fuente = getattr(evidencia, "fuente", None)
        if not fuente:
            if paquete.data_version:
                raise AccionNoPermitida("No se puede comprobar la fuente del expediente")
            return
        if refrescar := getattr(fuente, "refrescar", None):
            refrescar()
        version = fuente(fecha).version
    if version != paquete.data_version:
        raise AccionNoPermitida("Los datos cambiaron. Vuelva a analizar la propuesta.")
