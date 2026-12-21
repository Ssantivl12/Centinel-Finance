"""Lo que entrega un detector: la causa para deduplicar, la evidencia y cómo armar la alerta con el id asignado."""

from collections.abc import Callable
from dataclasses import dataclass

from contratos.alerta import Alerta, Metrica, PoliticaRef, Severidad, TipoAlerta
from contratos.consulta import ConsultaRegistrada


@dataclass(frozen=True)
class Fusion:
    """Si existe una alerta abierta de este tipo y causa, la detección se suma a ella en vez de crear otra."""
    tipo: TipoAlerta
    clave_causa: str
    metricas: list[Metrica]
    severidad: Severidad
    politica_refs: list[PoliticaRef]


@dataclass(frozen=True)
class Deteccion:
    tipo: TipoAlerta
    clave_causa: str
    consultas: list[ConsultaRegistrada]
    armar: Callable[[str], Alerta]
    suprimida_por: tuple[TipoAlerta, str] | None = None
    fusion: Fusion | None = None
