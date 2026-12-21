"""Contrato Alerta (plan, sección 6.1). Lo produce el Vigía."""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

VERSION_ALERTA = "2.2"


class TipoAlerta(StrEnum):
    margen_erosion = "margen_erosion"
    mora_creciente = "mora_creciente"
    quiebre_stock = "quiebre_stock"
    descuento_fuera_politica = "descuento_fuera_politica"
    cliente_en_fuga = "cliente_en_fuga"
    precio_fuera_lista = "precio_fuera_lista"
    venta_bajo_costo = "venta_bajo_costo"
    alza_costo_sin_ajuste = "alza_costo_sin_ajuste"
    oc_retrasada = "oc_retrasada"
    concentracion_cartera = "concentracion_cartera"
    cartera_vencida = "cartera_vencida"
    sobrecupo = "sobrecupo"
    anomalia_estadistica = "anomalia_estadistica"


class TipoEntidad(StrEnum):
    cliente = "cliente"
    sku = "sku"
    sku_bodega = "sku_bodega"
    linea = "linea"
    vendedor = "vendedor"
    proveedor = "proveedor"


class Severidad(StrEnum):
    critica = "critica"
    alta = "alta"
    media = "media"
    baja = "baja"


class Bandeja(StrEnum):
    bandeja = "bandeja"
    digest = "digest"


class EstadoAlerta(StrEnum):
    nueva = "nueva"
    en_analisis = "en_analisis"
    propuesta = "propuesta"
    evidencia_insuficiente = "evidencia_insuficiente"
    aprobada = "aprobada"
    rechazada = "rechazada"
    ejecutada = "ejecutada"
    resuelta = "resuelta"
    sin_resolver = "sin_resolver"
    error = "error"


class TipoImpacto(StrEnum):
    en_riesgo = "en_riesgo"
    recuperable = "recuperable"
    capital_inmovilizado = "capital_inmovilizado"
    perdida_realizada = "perdida_realizada"


class NivelConfianza(StrEnum):
    alta = "alta"
    media = "media"
    baja = "baja"


E = EstadoAlerta
TRANSICIONES: dict[EstadoAlerta, frozenset[EstadoAlerta]] = {
    E.nueva: frozenset({E.en_analisis}),
    E.en_analisis: frozenset({E.propuesta, E.evidencia_insuficiente}),
    E.propuesta: frozenset({E.aprobada, E.rechazada, E.en_analisis}),
    E.aprobada: frozenset({E.ejecutada, E.propuesta}),
    E.ejecutada: frozenset({E.resuelta, E.sin_resolver}),
    E.evidencia_insuficiente: frozenset({E.en_analisis}),
    E.rechazada: frozenset(),
    E.resuelta: frozenset(),
    E.sin_resolver: frozenset(),
    E.error: frozenset({E.en_analisis}),
}


def transicion_valida(desde: EstadoAlerta, hacia: EstadoAlerta) -> bool:
    return hacia == E.error or hacia in TRANSICIONES[desde]


class Entidad(BaseModel):
    tipo_entidad: TipoEntidad
    entidad_id: str
    etiqueta: str = Field(description="Texto para mostrar; la interfaz puede desenmascarar nombres")


class Impacto(BaseModel):
    monto_cop: int | None = Field(default=None, ge=0)
    tipo_impacto: TipoImpacto
    formula_id: str
    query_ids: list[str] = Field(min_length=1)
    horizonte_dias: int | None = None
    supuestos: list[str] = []
    exposicion_id: str | None = None


class Confianza(BaseModel):
    valor: float | None = Field(default=None, ge=0, le=1)
    nivel: NivelConfianza
    motivo: str
    naturaleza: str = "juicio_no_calibrado"


class Metrica(BaseModel):
    nombre: str
    valor: float
    linea_base: float | None = None
    unidad: str
    umbral: str | None = None
    query_id: str


class PoliticaRef(BaseModel):
    codigo: str = Field(description="FIN-POL-004, COM-POL-002 u OPE-POL-007")
    seccion: str


class Detector(BaseModel):
    detector_id: str
    detector_version: str


class CambioEstado(BaseModel):
    estado: EstadoAlerta
    actor: str
    en: datetime


class InformeGerente(BaseModel):
    """Notificación para el gerente: los hechos los calcula el código; Claude solo los redacta (o una plantilla)."""
    titular: str
    que_paso: str
    quien: str
    gravedad: str
    aporte_del_vendedor: str
    que_hacer: list[str]
    generado_por: Literal["claude", "openai", "plantilla"]
    modelo: str | None = None
    generado_en: datetime
    redaccion_intentada: bool = False
    cifras_verificadas: int = 0
    costo_usd: float | None = 0
    query_ids: list[str] = []


class Alerta(BaseModel):
    version_schema: str = VERSION_ALERTA
    alert_id: str
    tipo: TipoAlerta
    entidad: Entidad
    clave_causa: str = Field(description="Clave de deduplicación, p. ej. proveedor:PR08")
    alertas_agrupadas: int = Field(default=1, ge=1)
    titulo: str = Field(description="Frase armada con plantilla y cifras de consultas, no por el modelo")
    severidad: Severidad
    bandeja: Bandeja
    impacto: Impacto
    confianza: Confianza
    metricas: list[Metrica]
    evidence_refs: list[str] = Field(min_length=1)
    politica_refs: list[PoliticaRef] = []
    detector: Detector
    fecha_simulada: date
    estado: EstadoAlerta
    historial_estados: list[CambioEstado] = Field(min_length=1)
    creada_en: datetime
    relacionadas: list[str] = []
    episodio: str | None = None
    fin_senal: date | None = None
    data_version: str | None = None
    cerrada_por_recompra: bool = False
    estado_episodio: str = "activo"
    cierre_motivo: str | None = None
    cierre_fecha: date | None = None
    cierre_query_ids: list[str] = []
    informe: InformeGerente | None = Field(default=None, description="Mini informe para el gerente (ventas bajo costo)")
