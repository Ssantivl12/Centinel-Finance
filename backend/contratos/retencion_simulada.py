"""Estados y actuaciones de la operación manual de retención."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, computed_field

from contratos.cartera_simulada import EstadoFinancieroSimulado
from contratos.churn_simulado import SenalAusenciaSimulada
from contratos.cotizaciones import EvaluacionCotizacion
from contratos.quiebre_simulado import CasoQuiebreSimulado, DetalleQuiebreSimulado, Identificador, Texto

VarianteRetencion = Literal[
    "normal", "observar_retomar", "pago_tardio", "pago_fuera_de_ventana", "stock_antes",
    "stock_despues", "revision_tardia", "mora_61", "ruta_perdida", "cartera_sin_respuesta",
]
RolRetencion = Literal["comercial", "cliente", "cartera", "direccion_financiera", "supervisor_comercial"]
Version = Annotated[int, Field(ge=1)]
FormaPago = Literal["contado", "credito"]


class EntradaRetencion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_evento: Identificador
    rol: RolRetencion
    usuario: Texto
    motivo: Texto


class AccionRetencion(EntradaRetencion):
    accion: Literal[
        "contactar_cliente", "registrar_necesidad", "acordar_ventana", "observar", "retomar",
        "cerrar_seguimiento", "actualizar_cliente", "escalar_cartera", "escalar_bloqueo",
        "levantar_bloqueo",
    ]


class AcusarEscalamiento(EntradaRetencion):
    accion: Literal["acusar_escalamiento"]
    escalamiento_id: Identificador


class SolicitarEvidencia(EntradaRetencion):
    accion: Literal["solicitar_evidencia"]
    area: Literal["cartera", "compras", "bodega", "logistica"]


class PrepararOferta(EntradaRetencion):
    accion: Literal["preparar_oferta"]
    forma_pago: FormaPago
    descuento_pct: Annotated[int, Field(ge=0, le=100)]
    version_anterior: Version | None = None


class AccionOferta(EntradaRetencion):
    accion: Literal[
        "solicitar_revision", "emitir_cotizacion", "aceptar_cotizacion", "rechazar_cotizacion",
        "confirmar_pedido",
    ]
    version: Version


class ResolverRevisionRetencion(EntradaRetencion):
    accion: Literal["resolver_revision"]
    version: Version
    decision: Literal["autorizar", "pedir_ajuste", "rechazar"]


class RegistrarEnvioObservado(EntradaRetencion):
    accion: Literal["registrar_envio_observado"]
    version: Version
    enviado_en: AwareDatetime = Field(description="Fecha y hora del hecho con zona horaria")


class TratarEnvioObservado(EntradaRetencion):
    accion: Literal["tratar_envio_observado"]
    version: Version
    decision: Literal["mantener", "contactar", "proponer_ajuste"]


class RegistrarRecompra(EntradaRetencion):
    accion: Literal["registrar_recompra"]
    pedido_id: Identificador
    referencia: Texto


ComandoRetencion = Annotated[
    AccionRetencion | AcusarEscalamiento | SolicitarEvidencia | PrepararOferta | AccionOferta | ResolverRevisionRetencion
    | RegistrarEnvioObservado | TratarEnvioObservado | RegistrarRecompra,
    Field(discriminator="accion"),
]


class VentanaRetencion(BaseModel):
    cotizar_antes_de: datetime
    aceptar_antes_de: datetime
    confirmar_antes_de: datetime
    entrega_solicitada: datetime


class ConstanciaFinancieraRetencion(BaseModel):
    referencia: str
    efectiva_en: date
    conocida_en: datetime
    evaluacion: EstadoFinancieroSimulado


class EscalamientoRetencion(BaseModel):
    id: str
    destinatario: Literal["cartera", "direccion_financiera"]
    registrado_en: datetime
    acusado_en: datetime | None = None
    acusado_por: str | None = None


class OfertaRetencion(BaseModel):
    version: int
    preparada_en: datetime
    preparada_por: str
    forma_pago: FormaPago
    descuento_pct: int
    lista_cop: int
    neto_cop: int
    costo_cop: int
    total_con_iva_cop: int
    ventana: VentanaRetencion
    revision: Literal["sin_solicitud", "pendiente", "autorizada", "devuelta", "rechazada"] = "sin_solicitud"
    revision_en: datetime | None = None
    revision_por: str | None = None
    enviada_en: datetime | None = None
    aceptada_en: datetime | None = None
    aceptada_por: str | None = None
    rechazada_en: datetime | None = None
    sustituida_en: datetime | None = None
    confirmada_en: datetime | None = None
    evaluacion_emision: EvaluacionCotizacion | None = None
    evidencia_emision: ConstanciaFinancieraRetencion | None = None
    evidencia_confirmacion: ConstanciaFinancieraRetencion | None = None
    envio_observado: bool = False
    incidencia_emision: str | None = None
    tratamiento_envio: str | None = None


class RecompraRetencion(BaseModel):
    pedido_id: str
    referencia: str
    conocida_en: datetime
    atribucion: Literal["no_establecida"] = "no_establecida"


class DetalleRetencion(BaseModel):
    id: str
    variante: VarianteRetencion
    escenario_version: str = "retencion-1"
    reloj: datetime
    cliente_id: str = "FERRETERIA-NORTE"
    senal: SenalAusenciaSimulada
    causa_ausencia: Literal["abierta"] = "abierta"
    seguimiento: Literal["activo", "en_observacion", "cerrado"] = "activo"
    decision_seguimiento_en: datetime | None = None
    responsable_seguimiento: str | None = None
    motivo_seguimiento: str | None = None
    revisar_en: datetime | None = None
    contacto_en: datetime | None = None
    necesidad_conocida_en: datetime | None = None
    necesidad: str | None = None
    descuento_solicitado_pct: int = 5
    ventana: VentanaRetencion
    cartera: list[ConstanciaFinancieraRetencion] = Field(default_factory=list)
    pago_informado_en: datetime | None = None
    pago_verificado_en: datetime | None = None
    bloqueo_aplicado_en: datetime | None = None
    bloqueo_levantado_en: datetime | None = None
    escalamientos: dict[str, EscalamientoRetencion] = Field(default_factory=dict)
    ofertas: list[OfertaRetencion] = Field(default_factory=list)
    abastecimiento: DetalleQuiebreSimulado | None = None
    recompra: RecompraRetencion | None = None

    @computed_field
    @property
    def estado_episodio(self) -> Literal["abierto", "cerrado_por_recompra"]:
        return "cerrado_por_recompra" if self.recompra else "abierto"

    @computed_field
    @property
    def resultado_entrega_original(self) -> Literal["sin_compromiso", "pendiente", "cumplida", "incumplida"]:
        pedido = self.abastecimiento.pedidos["PED-01"] if self.abastecimiento else None
        if not pedido or not any(c.ruta_id == "ruta_original" for c in pedido.compromisos):
            return "sin_compromiso"
        if pedido.entrega_a_tiempo is True:
            return "cumplida"
        return "incumplida" if self.reloj > pedido.entrega_solicitada else "pendiente"

    @computed_field
    @property
    def etapa(self) -> str:
        if self.abastecimiento is not None:
            pedido = self.abastecimiento.pedidos["PED-01"]
            if pedido.compromisos:
                return {
                    "comprometido": "pedido_comprometido", "en_revision": "compromiso_en_revision",
                    "incidencia_entrega": "compromiso_en_revision",
                }.get(pedido.estado, pedido.estado)
        if self.seguimiento != "activo":
            return self.seguimiento
        if self.ofertas:
            oferta = self.ofertas[-1]
            ventana = oferta.ventana
            if ventana != self.ventana and self.reloj < self.ventana.cotizar_antes_de:
                return "oferta_en_preparacion"
            if oferta.incidencia_emision:
                return "en_revision"
            if oferta.rechazada_en or self.reloj >= ventana.confirmar_antes_de:
                return "en_revision"
            if oferta.aceptada_en:
                if self.bloqueo_aplicado_en and not self.bloqueo_levantado_en:
                    return "en_revision"
                if self.abastecimiento and self.abastecimiento.saldo_asignable["A"] < self.abastecimiento.pedidos["PED-01"].cantidad:
                    return "en_revision"
                if (oferta.forma_pago == "credito" and self.cartera
                        and self.cartera[-1].evaluacion.condicion == "solo_contado"):
                    return "en_revision"
                return "cotizacion_aceptada"
            if oferta.enviada_en and self.reloj <= ventana.aceptar_antes_de:
                return "cotizacion_enviada"
            if not oferta.enviada_en and self.reloj < ventana.cotizar_antes_de:
                return "oferta_en_preparacion"
            return "en_revision"
        if self.necesidad_conocida_en:
            return "oferta_en_preparacion" if self.reloj < self.ventana.cotizar_antes_de else "en_revision"
        return "en_diagnostico" if self.contacto_en else "en_revision"


class CasoRetencion(DetalleRetencion):
    abastecimiento: CasoQuiebreSimulado | None = None
    huellas_comandos: dict[str, str] = Field(default_factory=dict)
