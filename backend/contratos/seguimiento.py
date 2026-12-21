"""Feedback de utilidad separado de resultados observados y de atribución causal."""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class SeguimientoEntrada(BaseModel):
    fecha: date
    tipo: Literal["contacto", "observacion", "resultado"]
    nota: str = Field(min_length=10, max_length=2000)
    usuario: str = Field(min_length=1, max_length=100)


class Seguimiento(SeguimientoEntrada):
    seguimiento_id: str
    alert_id: str
    registrado_en: datetime


class Seguimientos(BaseModel):
    """Registro comercial. El resultado a 7, 30 y 60 días vive en DetalleAlerta.verificaciones."""
    registros: list[Seguimiento] = []


class CierreEpisodio(BaseModel):
    motivo: str = Field(min_length=10,max_length=2000)
    query_ids: list[str] = Field(min_length=1)
    usuario: str = Field(min_length=1,max_length=100)
    rol: Literal['gerencia','comercial','cartera']


class RevisionNotificacion(BaseModel):
    usuario: str = Field(min_length=1, max_length=100)
    rol: str = Field(min_length=1, max_length=40)
    nota: str | None = Field(default=None, max_length=1000)
    informe_generado_en: datetime = Field(description='Versión del informe que revisó el gerente')


class ActualizacionTarea(BaseModel):
    estado: Literal['realizada','fallida']
    fecha: date
    nota: str = Field(min_length=10,max_length=2000)
    usuario: str = Field(min_length=1,max_length=100)
    rol: Literal['gerencia','comercial','cartera','compras']
