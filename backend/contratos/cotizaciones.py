"""Contratos de la simulación comercial de cotizaciones."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Identificador = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")]
Version = Annotated[int, Field(ge=1)]
Importe = Annotated[int, Field(ge=0, le=10**15, strict=True)]
Observacion = Annotated[str, Field(min_length=1, max_length=1000)]
EtapaRegistrada = Literal["enviada", "aceptada", "venta_registrada"]
EtapaComercial = Literal["en_preparacion", "enviada", "aceptada", "venta_registrada"]
PruebaAutorizacion = Literal["ausente", "desconocida"]


class DatosCotizacion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    segmento: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    lista_cop: Annotated[int, Field(gt=0, le=10**15, strict=True)] | None = None
    neto_cop: Importe | None = None
    costo_cop: Importe | None = None


class ActorCotizaciones(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    usuario: Identificador
    rol: Literal["vendedor", "supervisor_comercial"]


class PrepararCotizacion(ActorCotizaciones):
    accion: Literal["preparar"]
    version: Version | None = None
    datos: DatosCotizacion


class SolicitarRevision(ActorCotizaciones):
    accion: Literal["solicitar_revision"]
    version: Version


class ResolverRevision(ActorCotizaciones):
    accion: Literal["resolver_revision"]
    version: Version
    decision: Literal["autorizar", "pedir_ajuste", "rechazar"]
    motivo: Observacion


class EmitirCotizacion(ActorCotizaciones):
    accion: Literal["emitir"]
    version: Version


class RegistrarEtapa(ActorCotizaciones):
    accion: Literal["registrar_etapa"]
    version: Version | None = None
    etapa: EtapaRegistrada
    fecha_hecho: date
    evidencia: Observacion
    datos: DatosCotizacion | None = None
    autorizacion_previa: PruebaAutorizacion | None = None


class RectificarCotizacion(ActorCotizaciones):
    accion: Literal["rectificar"]
    version: Version
    sobre: Literal["hecho_comercial", "intento_de_emision"] = "hecho_comercial"
    datos_verificados: DatosCotizacion | None = None
    autorizacion_previa: PruebaAutorizacion | None = None
    autorizacion_previa_fecha: date | None = None
    evidencia: Observacion


class ResolverCompromiso(ActorCotizaciones):
    accion: Literal["resolver_compromiso"]
    version: Version
    decision: Literal["mantener", "contactar", "proponer_ajuste"]
    motivo: Observacion


ComandoCotizacion = (PrepararCotizacion | SolicitarRevision | ResolverRevision | EmitirCotizacion |
                     RegistrarEtapa | RectificarCotizacion | ResolverCompromiso)


class EvaluacionCotizacion(BaseModel):
    resultado: Literal["cumple", "requiere_autorizacion", "fuera_de_politica", "indeterminada"]
    motivo: str
    descuento_efectivo_pct: float | None = None
    politica: tuple[str, ...] = ()


class RevisionCotizacion(BaseModel):
    estado: Literal["sin_solicitud", "pendiente", "autorizada", "devuelta", "rechazada"] = "sin_solicitud"
    fecha: date | None = None
    supervisor: Identificador | None = None
    motivo: str | None = None


class IncidenciaCotizacion(BaseModel):
    version: Version
    fecha_hecho: date
    etapa: EtapaComercial
    motivo: str
    datos: DatosCotizacion
    politica: tuple[str, ...] = ()
    vigente: bool = True


class TratamientoCompromiso(BaseModel):
    etapa: EtapaRegistrada
    decision: Literal["mantener", "contactar", "proponer_ajuste"]
    supervisor: Identificador
    motivo: str


class CotizacionSimulada(BaseModel):
    cotizacion_id: Identificador
    vendedor_id: Identificador
    version: Version = 1
    estado_comercial: EtapaComercial = "en_preparacion"
    datos: DatosCotizacion
    revision: RevisionCotizacion = Field(default_factory=RevisionCotizacion)
    hechos: dict[EtapaRegistrada, date] = Field(default_factory=dict)
    emision_controlada: bool = False
    autorizacion_observada: PruebaAutorizacion = "desconocida"
    autorizacion_previa_fecha: date | None = None
    datos_verificados: DatosCotizacion | None = None
    incidencias: list[IncidenciaCotizacion] = Field(default_factory=list)
    revision_compromiso_pendiente: bool = False
    motivo_revision_compromiso: str | None = None
    tratamiento: TratamientoCompromiso | None = None


class RestriccionCotizaciones(BaseModel):
    vendedor_id: Identificador
    estado: Literal["inactiva", "activa", "en_reevaluacion"] = "inactiva"
    semanas_fundamento: tuple[date, ...] = ()
    activa_desde: date | None = None
    levantada_en: date | None = None


class EstadoVendedorCotizaciones(BaseModel):
    restriccion: RestriccionCotizaciones
    semanas_con_incidencia: list[date]


class DetalleCotizacionSimulada(BaseModel):
    cotizacion: CotizacionSimulada
    evaluacion: EvaluacionCotizacion
    restriccion: RestriccionCotizaciones


class ResultadoCotizacionSimulada(DetalleCotizacionSimulada):
    resultado: Literal["registrado", "emitida", "emision_bloqueada"]
    motivo: str | None = None


class LevantarRestriccion(ActorCotizaciones):
    motivo: Observacion
