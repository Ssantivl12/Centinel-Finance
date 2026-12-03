"""Contratos del recorrido de diagnóstico de churn con datos sintéticos."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

EscenarioChurn = Literal["A", "B", "C"]
VarianteChurn = Literal["normal", "otra_bodega", "cartera_no_disponible"]
CondicionPago = Literal["sin_restriccion_por_mora", "solo_contado", "despacho_bloqueado", "indeterminada"]
Disponibilidad = Literal["sin_faltante_detectado", "faltante", "confirmada", "bodega_por_verificar"]
Intervencion = Literal["contactar_sujeto_a_condicion_de_pago", "verificar_disponibilidad", "contacto_diagnostico"]
Texto = Annotated[str, Field(min_length=1, max_length=1000)]


class SenalAusenciaSimulada(BaseModel):
    corte: date
    pedidos: int
    intervalo_dias: float
    ultima_compra: date
    recompra_esperada: date
    dias_sin_comprar: int
    referencia: str


class ConstanciaChurn(BaseModel):
    referencia: str
    fecha_efectiva: date
    fecha_registro: date


class ConstanciaCarteraChurn(ConstanciaChurn):
    fuente: Literal["cartera"] = "cartera"
    estado: Literal["factura_abierta", "pago_confirmado", "sin_saldo_vencido", "no_disponible"]
    factura_id: str | None = None
    vencimiento: date | None = None
    saldo_vencido_cop: int | None = None


class ConstanciaComprasChurn(ConstanciaChurn):
    fuente: Literal["compras"] = "compras"
    estado: Literal["faltante", "recepcion_confirmada", "sin_faltante_detectado"]
    sku: str
    bodega_id: str
    unidades_disponibles: int
    llegada_estimada: date | None = None


EvidenciaChurn = Annotated[ConstanciaCarteraChurn | ConstanciaComprasChurn, Field(discriminator="fuente")]


class DiagnosticoChurnSimulado(BaseModel):
    corte: date
    causa: Literal["desconocida"] = "desconocida"
    condicion_pago: CondicionPago
    dias_vencidos: int | None = None
    condicion_desde: date | None = None
    politica_id: str | None = None
    politica_version: int | None = None
    disponibilidad: Disponibilidad
    referencias: list[str]
    intervencion: Intervencion
    instruccion: str


class DecisionChurnSimulada(BaseModel):
    resultado: Literal["aceptar", "devolver"]
    usuario: str
    motivo: str
    fecha: date


class ContactoChurnSimulado(BaseModel):
    resultado: Literal["respondio", "sin_respuesta"]
    usuario: str
    nota: str
    fecha: date


class TareaChurnSimulada(BaseModel):
    id: str
    intervencion: Intervencion
    instruccion: str
    responsable: Literal["comercial"] = "comercial"
    fecha_creacion: date
    fecha_revision: date
    estado: Literal["pendiente", "en_revision", "contacto_registrado", "suspendida", "cancelada"] = "pendiente"
    contacto: ContactoChurnSimulado | None = None


class PlanChurnSimulado(BaseModel):
    version: int
    diagnostico: DiagnosticoChurnSimulado
    vigente: bool = True
    decision: DecisionChurnSimulada | None = None
    tarea: TareaChurnSimulada | None = None


class RecompraChurnSimulada(ConstanciaChurn):
    fuente: Literal["pedidos_sinteticos"] = "pedidos_sinteticos"
    atribucion: Literal["no_establecida"] = "no_establecida"


class SeguimientoComercialChurn(BaseModel):
    estado: Literal["en_observacion", "cerrado_sin_intervencion", "activo"]
    version: int
    usuario: str
    motivo: str
    fecha: date
    revisar_en: date | None = None


class CasoChurnSimulado(BaseModel):
    id: str
    escenario: EscenarioChurn
    variante: VarianteChurn
    cliente_id: str
    sku_habitual: str
    bodega_id: str
    estado_episodio: Literal["ausencia_abierta", "recompra_observada"] = "ausencia_abierta"
    senal: SenalAusenciaSimulada
    evidencia: list[EvidenciaChurn] = Field(default_factory=list)
    planes: list[PlanChurnSimulado] = Field(default_factory=list)
    recompra: RecompraChurnSimulada | None = None
    seguimiento_comercial: SeguimientoComercialChurn | None = None


class EventoChurn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class InvestigarChurn(EventoChurn):
    accion: Literal["investigar"]


class IncorporarHechoChurn(EventoChurn):
    accion: Literal["incorporar_hecho"]
    hecho: Literal["pago_tardio", "recepcion_confirmada", "cartera_disponible", "recompra"]


class AplicarPlanChurn(EventoChurn):
    accion: Literal["aplicar"]
    version: int = Field(ge=1)


class DecidirPlanChurn(EventoChurn):
    accion: Literal["decidir"]
    version: int = Field(ge=1)
    usuario: Texto
    rol: Texto
    decision: Literal["aceptar", "devolver"]
    motivo: Texto


class DecidirSeguimientoChurn(EventoChurn):
    accion: Literal["decidir_seguimiento"]
    version: int = Field(ge=1)
    usuario: Texto
    rol: Texto
    decision: Literal["observar", "cerrar_sin_intervencion", "retomar"]
    motivo: Texto


class RegistrarContactoChurn(EventoChurn):
    accion: Literal["registrar_contacto"]
    version: int = Field(ge=1)
    usuario: Texto
    rol: Texto
    resultado: Literal["respondio", "sin_respuesta"]
    nota: Texto


ComandoChurn = (InvestigarChurn | IncorporarHechoChurn | AplicarPlanChurn | DecidirPlanChurn
                | DecidirSeguimientoChurn | RegistrarContactoChurn)
