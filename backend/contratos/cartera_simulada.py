"""Contratos del simulador de confirmación de pedidos y seguimiento de mora."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Identificador = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")]
Motivo = Annotated[str, Field(min_length=1, max_length=1000)]
Importe = Annotated[int, Field(gt=0, le=1_000_000_000_000, strict=True)]
CondicionCartera = Literal["sin_restriccion_por_mora", "solo_contado", "despacho_bloqueado", "indeterminada"]
RespuestaAvisoPago = Literal["cambio_confirmado", "evidencia_insuficiente", "sin_cambio"]


class FacturaSimulada(BaseModel):
    factura_id: Identificador
    importe_cop: Importe
    emision: date
    vencimiento: date

    @model_validator(mode="after")
    def validar_plazo(self):
        if self.vencimiento <= self.emision:
            raise ValueError("El vencimiento debe ser posterior a la emisión")
        return self


class DatosPagoCartera(BaseModel):
    pago_id: Identificador
    factura_id: Identificador
    importe_cop: Importe
    fecha_efectiva: date


class PagoCarteraSimulada(BaseModel):
    datos: DatosPagoCartera
    informado_en: date
    verificado_en: date | None = None
    verificado_por: str | None = None


class EstadoFinancieroSimulado(BaseModel):
    corte: date
    conocido_en: date
    condicion: CondicionCartera
    saldo_abierto_cop: int | None = None
    saldo_vencido_cop: int | None = None
    dias_vencidos: int | None = None
    desde: date | None = None
    cupo_cop: int
    facturas_vencidas: list[str] = Field(default_factory=list)
    pagos_verificados: list[str] = Field(default_factory=list)
    politica_id: str | None = None
    politica_version: int | None = None


class TerminosPedidoCartera(BaseModel):
    importe_con_iva_cop: Importe
    forma_pago: Literal["credito", "contado"]
    constancia_contado: Motivo | None = None


class IntentoPedidoCartera(BaseModel):
    intento_id: Identificador
    version: int
    usuario: str
    resultado: Literal["confirmado", "solo_contado", "cupo_excedido", "indeterminado",
                       "revision_despacho", "aceptacion_contado_pendiente"]
    evaluacion: EstadoFinancieroSimulado
    exposicion_cop: int | None = None


class PedidoCarteraSimulada(BaseModel):
    versiones: list[TerminosPedidoCartera]
    confirmado: IntentoPedidoCartera | None = None
    intentos: dict[str, IntentoPedidoCartera] = Field(default_factory=dict)


class RevisionAvisoPagoCartera(BaseModel):
    resultado: RespuestaAvisoPago
    usuario: str
    motivo: str
    fecha: date


class AvisoCarteraSimulada(BaseModel):
    tipo: Literal["pago_mas_lento", "evidencia_insuficiente_60_dias"]
    fecha: date
    ciclo: int
    facturas: list[str] = Field(default_factory=list)
    promedio_base_dias: float | None = None
    promedio_reciente_dias: float | None = None
    revision: RevisionAvisoPagoCartera | None = None


class RevisionObservacionCartera(BaseModel):
    decision: Literal["continuar", "archivar_sin_evidencia"]
    usuario: str
    motivo: str
    fecha: date


class EpisodioCarteraSimulada(BaseModel):
    numero: int
    estado: Literal["mora_activa", "en_observacion", "regularizado", "rectificado", "cerrado_sin_evidencia"]
    tramo_alto_desde: date
    abierto_en: date
    max_dias_observados: int
    observacion_desde: date | None = None
    ciclo_observacion: int = 0
    facturas_puntuales: list[str] = Field(default_factory=list)
    avisos: list[AvisoCarteraSimulada] = Field(default_factory=list)
    revision: RevisionObservacionCartera | None = None
    cerrado_en: date | None = None


class BloqueoDespachoSimulado(BaseModel):
    aplicado_en: date
    levantado_en: date | None = None
    levantado_por: str | None = None
    motivo: str | None = None


class CasoCarteraSimulada(BaseModel):
    id: Identificador
    abierto_en: date
    cupo_cop: int
    facturas: dict[str, FacturaSimulada]
    facturas_registradas: dict[str, date]
    pagos: dict[str, PagoCarteraSimulada] = Field(default_factory=dict)
    disponibilidad: dict[date, bool] = Field(default_factory=dict)
    pedido: PedidoCarteraSimulada | None = None
    episodios: list[EpisodioCarteraSimulada] = Field(default_factory=list)
    bloqueos: list[BloqueoDespachoSimulado] = Field(default_factory=list)


class DetalleCarteraSimulada(BaseModel):
    caso: CasoCarteraSimulada
    condicion_actual: EstadoFinancieroSimulado
    bloqueo_aplicado: bool
    resultado_intento: IntentoPedidoCartera | None = None


class EventoCartera(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    usuario: Motivo
    rol: Motivo


class PrepararPedidoCartera(EventoCartera):
    accion: Literal["preparar"]
    version: Annotated[int, Field(ge=1)] | None = None
    terminos: TerminosPedidoCartera


class ConfirmarPedidoCartera(EventoCartera):
    accion: Literal["confirmar"]
    version: Annotated[int, Field(ge=1)]
    intento_id: Identificador


class RegistrarFacturaCartera(EventoCartera):
    accion: Literal["registrar_factura"]
    factura: FacturaSimulada


class RegistrarPagoCartera(EventoCartera):
    accion: Literal["informar_pago", "verificar_pago"]
    pago: DatosPagoCartera


class RegistrarFuenteCartera(EventoCartera):
    accion: Literal["registrar_fuente"]
    disponible: bool
    motivo: Motivo


class RevisarObservacionCartera(EventoCartera):
    accion: Literal["revisar_observacion"]
    decision: Literal["continuar", "archivar_sin_evidencia"]
    motivo: Motivo


class RevisarAvisoPagoCartera(EventoCartera):
    accion: Literal["revisar_aviso_pago"]
    episodio: Annotated[int, Field(ge=1)]
    ciclo: Annotated[int, Field(ge=1)]
    resultado: RespuestaAvisoPago
    motivo: Motivo


class LevantarBloqueoCartera(EventoCartera):
    accion: Literal["levantar_bloqueo"]
    motivo: Motivo


ComandoCartera = (PrepararPedidoCartera | ConfirmarPedidoCartera | RegistrarFacturaCartera | RegistrarPagoCartera
                 | RegistrarFuenteCartera | RevisarObservacionCartera | RevisarAvisoPagoCartera | LevantarBloqueoCartera)
