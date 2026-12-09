"""Contratos de solo lectura de la investigación."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Mapping, Protocol


@dataclass(frozen=True)
class Hecho:
    id: str
    tipo: str
    entidad: str
    fuente: str
    ocurrio: datetime
    conocido: datetime
    disponible: datetime
    orden: int
    datos: Mapping


class Consulta(StrEnum):
    PEDIDO = "pedido"
    FINANZAS = "finanzas"
    ABASTECIMIENTO = "abastecimiento"
    COSTO_Y_LISTA = "costo_y_lista"


@dataclass(frozen=True)
class Caso:
    flujo: str
    senal: str
    entidad: str
    disparador: Hecho
    soporte: tuple[Hecho, ...] = ()
    historial: tuple[datetime, ...] = ()

    @property
    def id(self):
        return f"{self.flujo}:{self.entidad}:{self.disparador.id}"


class Evidencia(Protocol):
    revision: str
    hechos: tuple[Hecho, ...]
    historial: Mapping[str, tuple[datetime, ...]]

    def consultar(self, consulta: Consulta, caso: Caso) -> tuple[Hecho, ...]: ...
