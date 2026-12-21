"""Acciones que la política de crédito permite por tramo de mora (FIN-POL-004) y su impacto, calculado en Python."""

from dataclasses import dataclass
from typing import Any

from contratos.consulta import ConsultaRegistrada
from contratos.paquete import Alternativa, ImpactoEsperado

TRAMOS = ("1_15", "16_30", "31_60", "mas_60")
MAX_ALTERNATIVAS = 3


@dataclass(frozen=True)
class AccionMora:
    accion_id: str
    tramo: str
    descripcion: str
    responsable: str
    permitida_por: str


ACCIONES_MORA = (
    AccionMora("recordatorio_pago", "1_15", "Enviar recordatorio de pago por escrito con copia al vendedor.",
               "Analista de cartera", "FIN-POL-004 secciones 4 y 6, tramo 1 a 15 días"),
    AccionMora("llamada_acuerdo_pago", "16_30", "Llamar al cliente, acordar un plan de pago y alertar al vendedor.",
               "Analista de cartera y vendedor", "FIN-POL-004 sección 4, tramo 16 a 30 días"),
    AccionMora("pedidos_solo_contado", "31_60", "Pasar los pedidos nuevos del cliente a contado hasta normalizar la cartera.",
               "Jefe de cartera", "FIN-POL-004 sección 4, tramo 31 a 60 días"),
    AccionMora("bloqueo_despachos", "mas_60", "Bloquear despachos y escalar el caso a la Dirección Financiera.",
               "Dirección Financiera", "FIN-POL-004 sección 4, más de 60 días"),
)
REVISAR_CUPO = AccionMora("revisar_cupo", "", "Revisar el cupo de crédito del cliente con la Dirección Financiera.",
                          "Dirección Financiera", "FIN-POL-004 sección 3, saldo abierto sobre el cupo")


def tramo_mora(max_dias_vencido: int | None) -> str | None:
    if max_dias_vencido is None or max_dias_vencido <= 0:
        return None
    if max_dias_vencido <= 15:
        return "1_15"
    if max_dias_vencido <= 30:
        return "16_30"
    if max_dias_vencido <= 60:
        return "31_60"
    return "mas_60"


def filas(consulta: ConsultaRegistrada) -> list[dict[str, Any]]:
    return [dict(zip(consulta.columnas, fila)) for fila in consulta.filas]


def por_nombre(consultas: dict[str, ConsultaRegistrada], nombre: str) -> ConsultaRegistrada:
    for consulta in consultas.values():
        if consulta.nombre == nombre:
            return consulta
    raise KeyError(f"Falta la consulta {nombre} en la evidencia")


def _alternativa(accion: AccionMora, parametros: dict[str, Any], monto: int, formula_id: str,
                 query_id: str, supuesto: str) -> Alternativa:
    return Alternativa(
        accion_id=accion.accion_id, descripcion=accion.descripcion, parametros=parametros,
        impacto_esperado=ImpactoEsperado(monto_cop=monto, formula_id=formula_id, supuestos=[supuesto], query_ids=[query_id]),
        permitida_por=accion.permitida_por, responsable=accion.responsable,
    )


def alternativas_mora(consultas: dict[str, ConsultaRegistrada]) -> list[Alternativa]:
    """Acción del tramo actual primero, luego revisión de cupo si aplica, luego los tramos anteriores."""
    exposicion_q = por_nombre(consultas, "exposicion_cliente")
    antiguedad_q = por_nombre(consultas, "antiguedad_cartera")
    if not (datos := filas(exposicion_q)):
        return []
    exposicion = datos[0]
    saldos = {f["tramo"]: f["saldo_cop"] for f in filas(antiguedad_q)}
    parametros = {"cliente_id": exposicion["cliente_id"]}

    candidatas: list[Alternativa] = []
    tramo = tramo_mora(exposicion["max_dias_vencido"])
    if tramo:
        alcanzados = TRAMOS[: TRAMOS.index(tramo) + 1]
        for accion in sorted((a for a in ACCIONES_MORA if a.tramo in alcanzados), key=lambda a: -TRAMOS.index(a.tramo)):
            saldo = saldos.get(accion.tramo, 0)
            if saldo > 0:
                candidatas.append(_alternativa(
                    accion, parametros, saldo, f"saldo_tramo_{accion.tramo}", antiguedad_q.query_id,
                    "Saldo del tramo según la antigüedad de facturas abiertas al corte"))
    exceso = exposicion["saldo_abierto_cop"] - exposicion["cupo_cop"]
    if exceso > 0:
        candidatas.insert(1, _alternativa(
            REVISAR_CUPO, parametros, exceso, "exceso_sobre_cupo", exposicion_q.query_id,
            "Saldo abierto menos cupo de crédito al corte"))
    if not candidatas and any(q.nombre=='regla_mora' for q in consultas.values()):
        candidatas.append(Alternativa(accion_id='revision_pago', descripcion='Investigar el deterioro del pago con Cartera y el vendedor.',
            parametros=parametros, responsable='Cartera', roles_permitidos=['gerencia','cartera'],
            permitida_por='FIN-POL-004 sección 5; diagnóstico sin modificar condiciones',
            impacto_esperado=ImpactoEsperado(formula_id='beneficio_no_estimable_sin_resultados',
                query_ids=[exposicion_q.query_id], naturaleza='no_cuantificado'),
            riesgos=['Los pagos observados excluyen facturas todavía impagas.']))
    for a in candidatas:
        a.roles_permitidos=['gerencia','cartera']
        a.impacto_esperado.naturaleza='exposicion_no_beneficio'
        a.impacto_esperado.supuestos.append('La acción no garantiza recuperar este saldo.')
    return candidatas[:MAX_ALTERNATIVAS]
