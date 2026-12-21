"""Consumo observado: respuestas del proveedor, separado de los paquetes de decisión."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ConsumoModelo(BaseModel):
    proveedor: Literal['claude', 'jev', 'openai']
    modelo: str
    llamadas: int = 0
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_usd: float = 0
    llamadas_sin_tarifa: int = 0


class ConsumoProveedor(BaseModel):
    proveedor: Literal['claude', 'jev', 'openai']
    llamadas: int = 0
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_usd: float = 0
    llamadas_sin_tarifa: int = 0
    modelos: list[ConsumoModelo] = Field(default_factory=list)


class ConsumoIA(BaseModel):
    proveedores: list[ConsumoProveedor]
    llamadas: int
    tokens: int
    costo_usd: float = Field(description='Estimación con las tarifas configuradas; excluye llamadas sin tarifa conocida.')
    llamadas_sin_tarifa: int
    desde: datetime | None
    hasta: datetime | None
    persistente: bool
    alcance: str
