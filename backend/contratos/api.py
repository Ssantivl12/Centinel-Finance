"""Respuestas de la API pública (plan, sección 6.3)."""

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from contratos.alerta import Alerta, Metrica
from contratos.consulta import ConsultaRegistrada
from contratos.paquete import DecisionPackage
from contratos.ejecucion import EjecucionSandbox
from contratos.seguimiento import Seguimiento


class EstadoSimulacion(BaseModel):
    fecha_simulada: date
    fecha_inicio: date
    fecha_fin: date


class ResultadoAvance(BaseModel):
    fecha_simulada: date
    alertas_creadas: list[str]


class ListaAlertas(BaseModel):
    total_en_riesgo_cop: int
    alertas: list[Alerta]


class ResultadoSeguimiento(StrEnum):
    en_curso = "en_curso"
    resuelta = "resuelta"
    sin_resolver = "sin_resolver"


class VerificacionResultado(BaseModel):
    """Verificación de resultado de una alerta ejecutada, a 7, 30 o 60 días simulados de la ejecución."""
    horizonte_dias: int
    fecha_ejecucion: date
    fecha_revision: date
    resultado: ResultadoSeguimiento
    etiqueta: str = Field(description="Etiqueta de resultado para aprendizaje, p. ej. pagó o no pagó")
    problema_activo: bool = Field(description="El detector todavía dispara en la fecha de revisión")
    resumen: str = Field(description="Frase armada con plantilla y cifras de consultas, no por el modelo")
    metricas: list[Metrica]


class DetalleAlerta(BaseModel):
    alerta: Alerta
    paquete: DecisionPackage | None
    consultas: list[ConsultaRegistrada]
    verificaciones: list[VerificacionResultado] = []
    ejecuciones: list[EjecucionSandbox] = []


class EventoBitacora(BaseModel):
    secuencia: int
    tipo: str
    alert_id: str | None
    datos: dict[str, Any]
    en: datetime
    huella_anterior: str
    huella: str


class Bitacora(BaseModel):
    integra: bool
    eventos: list[EventoBitacora]


class FrenteExpediente(BaseModel):
    detalle: DetalleAlerta
    seguimientos: list[Seguimiento]
    pasos_disponibles: list[str]


class Expediente(BaseModel):
    origen: str
    corte: date
    frentes: list[FrenteExpediente]
    bitacora: Bitacora


class Error(BaseModel):
    codigo: str
    mensaje: str
    detalle: Any = None
