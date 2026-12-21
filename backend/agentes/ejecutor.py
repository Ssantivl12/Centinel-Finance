"""Guardrails y ejecución en sandbox: ninguna acción toca sistemas reales."""

from datetime import datetime, timedelta, timezone
from typing import Any

from agentes.acciones import filas, por_nombre
from contratos.alerta import Alerta
from contratos.consulta import ConsultaRegistrada
from contratos.paquete import Alternativa
from plataforma.almacen import Almacen

INMUTABLES = ("cliente_id", "vendedor_id", "oferta", "proveedor_id", "sku", "skus", "linea", "precios_lista",
              "bodega_id", "cantidad")


class AccionNoPermitida(Exception):
    pass


def validar(alternativa: Alternativa, parametros: dict[str, Any]) -> None:
    sobrantes = set(parametros) - set(alternativa.parametros)
    if sobrantes:
        raise AccionNoPermitida(f"Parámetros no permitidos: {', '.join(sorted(sobrantes))}")
    for clave in INMUTABLES:
        if clave in alternativa.parametros and parametros.get(clave) != alternativa.parametros[clave]:
            raise AccionNoPermitida(f"No se puede cambiar {clave} de la acción propuesta")
    if alternativa.pasos:
        vistos=set()
        for paso in alternativa.pasos:
            if paso.paso_id in vistos or any(d not in vistos for d in paso.depende_de):
                raise AccionNoPermitida('Dependencias inválidas o pasos duplicados')
            if paso.tipo not in ('borrador_contacto','tarea','condicion_comercial','oferta_borrador'):
                raise AccionNoPermitida('Tipo de paso no permitido')
            vistos.add(paso.paso_id)
        if set(parametros) != set(alternativa.parametros):
            raise AccionNoPermitida('Faltan parámetros de la acción')
        if not isinstance(parametros.get('nota'),str) or len(parametros['nota'])>1000:
            raise AccionNoPermitida('La nota debe ser texto de hasta 1000 caracteres')
        plazo=parametros.get('plazo_dias')
        if isinstance(plazo,bool) or not isinstance(plazo,int) or not 1<=plazo<=30:
            raise AccionNoPermitida('El plazo debe estar entre 1 y 30 días')


def _pesos(monto: int) -> str:
    return "$ " + f"{monto:,}".replace(",", ".")


def _artefactos(alerta: Alerta, alternativa: Alternativa, parametros: dict[str, Any],
                consultas: dict[str, ConsultaRegistrada]) -> list[dict[str, Any]]:
    cliente = parametros.get("cliente_id", alerta.entidad.entidad_id)
    desde = alerta.fecha_simulada.isoformat()
    if alternativa.pasos:
        return [{'paso_id':p.paso_id,'tipo':p.tipo,'responsable':p.responsable,
                 'descripcion':p.descripcion,'depende_de':p.depende_de,'estado':'borrador',
                  'nota':parametros['nota'],
                  **({'oferta':parametros['oferta']} if p.tipo=='oferta_borrador' and 'oferta' in parametros else {}),
                 'vence':(alerta.fecha_simulada+timedelta(days=parametros['plazo_dias'])).isoformat()}
                for p in alternativa.pasos]
    tarea = {"tipo": "tarea", "responsable": alternativa.responsable, "descripcion": alternativa.descripcion,
             "vence": (alerta.fecha_simulada + timedelta(days=2)).isoformat()}
    if alternativa.accion_id == "recordatorio_pago":
        vencido = filas(por_nombre(consultas, "exposicion_cliente"))[0]["saldo_vencido_cop"]
        return [{"tipo": "borrador_correo", "para": f"Cliente {cliente}", "copia": "Vendedor responsable",
                 "asunto": "Recordatorio de pago",
                 "cuerpo": (f"Estimado cliente: a la fecha registramos un saldo vencido de {_pesos(vencido)}. "
                            "Le agradecemos ponerse al día o contactarnos para acordar un plan de pago.")}]
    if alternativa.accion_id == "pedidos_solo_contado":
        return [{"tipo": "condicion_comercial", "cliente_id": cliente, "condicion": "solo_contado", "desde": desde}, tarea]
    if alternativa.accion_id == "bloqueo_despachos":
        return [{"tipo": "condicion_comercial", "cliente_id": cliente, "condicion": "despachos_bloqueados", "desde": desde}, tarea]
    return [tarea]


def ejecutar(almacen: Almacen, alerta: Alerta, alternativa: Alternativa, parametros: dict[str, Any],
             consultas: dict[str, ConsultaRegistrada]) -> dict[str, Any]:
    clave = f"{alerta.alert_id}:{alternativa.accion_id}"
    paquete = almacen.paquetes.get(alerta.alert_id)
    if paquete and (alternativa.pasos or paquete.version_paquete > 1):
        clave = f'{clave}:v{paquete.version_paquete}'
    if clave in almacen.sandbox:
        return almacen.sandbox[clave]
    artefactos = _artefactos(alerta, alternativa, parametros, consultas)
    for i, artefacto in enumerate(artefactos):
        artefacto.setdefault('paso_id', f'{alternativa.accion_id}-{i}')
        artefacto.setdefault('estado', 'borrador')
        artefacto.setdefault('responsable', alternativa.responsable)
        artefacto.setdefault('depende_de', [artefactos[i-1]['paso_id']] if i else [])
    resultado = {"clave": clave, "accion_id": alternativa.accion_id, 'alert_id':alerta.alert_id,
                 'fecha_simulada':str(almacen.fecha_simulada),
                 'version_paquete':almacen.paquetes[alerta.alert_id].version_paquete if alerta.alert_id in almacen.paquetes else None,
                 "artefactos": artefactos,
                 "ejecutado_en": datetime.now(timezone.utc).isoformat()}
    almacen.sandbox[clave] = resultado
    return resultado
