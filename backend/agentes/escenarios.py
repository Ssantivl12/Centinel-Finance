"""Registro de escenarios: agregar un tipo de alerta es registrar sus consultas, acciones y políticas aquí,
sin tocar el grafo. Guía: docs/guias/agregar-un-modulo.md."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import psycopg

from agentes.acciones import alternativas_mora
from agentes import descuentos, margen, quiebre
from agentes.consultas import consultas_mora
from agentes.politicas import FIN_POL_004, COM_POL_002, OPE_POL_007, Extracto
from agentes.retencion import alternativas_retencion
from agentes.riesgo_mora import riesgo_mora
from datos.mora import consultas as consultas_mora_snapshot
from contratos.alerta import Alerta, TipoAlerta
from contratos.consulta import ConsultaRegistrada
from contratos.paquete import Alternativa
from vigia.mora import consulta_deteccion


@dataclass(frozen=True)
class Escenario:
    tipo: TipoAlerta
    contexto: str
    modulo_politicas: str
    politicas: tuple[Extracto, ...]
    consultas: Callable[[psycopg.Connection, Alerta], list[ConsultaRegistrada]]
    alternativas: Callable[[dict[str, ConsultaRegistrada]], list[Alternativa]]
    desde_snapshot: Callable[[Any, Alerta], list[ConsultaRegistrada]] | None = None
    prefiere_sql: bool = False
    preguntas_jev: Callable[[list[Alternativa], dict[str, ConsultaRegistrada]], tuple[dict, dict]] | None = None


EVIDENCIA_CARTERA = (
    "deteccion_mora es la tendencia de pago: mediana de días de pago de facturas recientes frente al histórico. "
    "riesgo_mora_ml y factores_riesgo_ml son un modelo estadístico entrenado con el historial de facturas hasta el "
    "día de corte: es evidencia de apoyo, no prueba. Si lo citas, preséntalo como probabilidad estimada por el modelo, "
    "con su puesto entre los clientes; si dice sin_modelo, no lo uses.")


def bases_cartera(conexion: psycopg.Connection, alerta: Alerta) -> list[ConsultaRegistrada]:
    """Misma evidencia para todos los casos de cartera de un cliente: tendencia, antigüedad, exposición y modelo."""
    cliente, corte = alerta.entidad.entidad_id, alerta.fecha_simulada
    return [consulta_deteccion(conexion, cliente, corte), *consultas_mora(conexion, cliente, corte)]


def _consultas_cartera(conexion: psycopg.Connection, alerta: Alerta) -> list[ConsultaRegistrada]:
    return [*bases_cartera(conexion, alerta), *riesgo_mora(conexion, alerta.entidad.entidad_id, alerta.fecha_simulada)]


def _cartera(tipo: TipoAlerta, contexto: str) -> Escenario:
    return Escenario(tipo=tipo, modulo_politicas="mora", contexto=f"{contexto} {EVIDENCIA_CARTERA}", politicas=FIN_POL_004,
                     consultas=_consultas_cartera, alternativas=alternativas_mora,
                     desde_snapshot=consultas_mora_snapshot, prefiere_sql=True)


ESCENARIOS: dict[TipoAlerta, Escenario] = {
    TipoAlerta.cliente_en_fuga: Escenario(
        tipo=TipoAlerta.cliente_en_fuga, modulo_politicas="churn",
        contexto=("Caso comercial independiente: interrupción o deterioro parcial, no abandono confirmado. "
                  "La mora tiene su propio expediente. Investiga relaciones sin asumir causalidad. "
                  "Distingue actividad residual, ticket, frecuencia, mezcla y migración interna; "
                  "un cambio de canal o vendedor con continuidad total no demuestra fuga. "
                  "No confirmes estacionalidad anual con un solo ciclo. Cohortes compartidas no prueban "
                  "responsabilidad del vendedor/proveedor ni bajas simultáneas. Explica consecuencias posibles "
                  "del hecho y de cada sugerencia, supuestos y evidencia faltante. Si la causa no se encuentra, "
                  "indica investigar y seguir si el patrón persiste o se extiende; no inventes una explicación. "
                  "No hay CRM, motivo de salida ni evidencia causal: etiqueta la causa como hipótesis o desconocida. "
                  "Una aprobación no demuestra éxito; una exposición no es recuperación garantizada."),
        politicas=(*FIN_POL_004, *COM_POL_002, *OPE_POL_007),
        consultas=lambda conexion, alerta: [],
        alternativas=alternativas_retencion,
    ),
    TipoAlerta.descuento_fuera_politica: Escenario(
        tipo=TipoAlerta.descuento_fuera_politica, modulo_politicas="descuentos",
        contexto=descuentos.CONTEXTO,
        politicas=COM_POL_002,
        consultas=lambda conexion, alerta: [],
        alternativas=descuentos.alternativas_descuentos,
        desde_snapshot=descuentos.evidencia,
    ),
    TipoAlerta.margen_erosion: Escenario(
        tipo=TipoAlerta.margen_erosion, modulo_politicas="pricing",
        contexto=margen.CONTEXTO_MARGEN,
        politicas=(*OPE_POL_007, *COM_POL_002),
        consultas=lambda conexion, alerta: [],
        alternativas=margen.alternativas_margen,
        desde_snapshot=margen.evidencia,
    ),
    TipoAlerta.quiebre_stock: Escenario(
        tipo=TipoAlerta.quiebre_stock, modulo_politicas="inventario",
        contexto=quiebre.CONTEXTO,
        politicas=OPE_POL_007,
        consultas=lambda conexion, alerta: [],
        alternativas=quiebre.alternativas_quiebre,
        desde_snapshot=quiebre.evidencia,
        preguntas_jev=quiebre.preguntas_jev,
    ),
    TipoAlerta.precio_fuera_lista: Escenario(
        tipo=TipoAlerta.precio_fuera_lista, modulo_politicas="pricing",
        contexto=margen.CONTEXTO_PRECIO,
        politicas=(*OPE_POL_007, *COM_POL_002),
        consultas=lambda conexion, alerta: [],
        alternativas=margen.alternativas_margen,
        desde_snapshot=margen.evidencia,
    ),
    **{e.tipo: e for e in (
        _cartera(TipoAlerta.mora_creciente,
                 "Un cliente paga cada vez más tarde frente a su propio histórico. Interesa si el deterioro es sostenido, "
                 "cuánto saldo está vencido y en qué tramo, si sigue comprando y si supera su cupo."),
        _cartera(TipoAlerta.cartera_vencida,
                 "Un cliente entró a un tramo de mora de más de 15 días (FIN-POL-004 sección 4) sin alerta de tendencia: "
                 "puede ser un atraso puntual o una factura aislada sin pagar. Interesa cuánto está vencido, en qué "
                 "tramo, si es un patrón o un caso aislado, y qué acción manda la política para ese tramo."),
        _cartera(TipoAlerta.sobrecupo,
                 "El saldo abierto de un cliente supera su cupo de crédito y tiene facturas con más de 15 días vencidas. "
                 "La política (FIN-POL-004 sección 3) no permite pedidos que dejen el saldo sobre el cupo sin aprobación "
                 "de la Dirección Financiera. Interesa cuánto excede el cupo, cuánto está vencido y si sigue comprando."),
        _cartera(TipoAlerta.concentracion_cartera,
                 "Un cliente concentra más del 10% de toda la cartera vencida de la empresa (FIN-POL-004 sección 5), sin "
                 "alerta de tendencia abierta. Interesa cuánto pesa en el vencido total, en qué tramo está y el riesgo "
                 "de que no pague."),
    )},
}
