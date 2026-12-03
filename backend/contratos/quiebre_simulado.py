"""Contratos de la operación sintética de Compras, Bodega, Logística y Comercial."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, computed_field

VarianteQuiebre = Literal["normal", "perdida_ventana"]
PedidoId = Literal["PED-01", "PED-02"]
RutaId = Literal["ruta_original", "ruta_recuperacion"]
RolQuiebre = Literal["compras", "bodega", "logistica", "comercial", "gerencia", "cliente"]
Texto = Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]
Identificador = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")]


class AvanceQuiebre(BaseModel):
    hasta: AwareDatetime


class EntradaQuiebre(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_evento: Identificador
    rol: RolQuiebre
    usuario: Texto
    motivo: Texto


class AccionComprasQuiebre(EntradaQuiebre):
    accion: Literal["contactar_proveedor", "escalar_sobrecosto", "aprobar_sobrecosto",
                    "rechazar_sobrecosto", "escalar_bodega"]


class AccionPedidoQuiebre(EntradaQuiebre):
    accion: Literal["avisar_cliente", "escalar_compromiso", "escalar_prioridad", "comprometer", "despachar",
                    "entregar", "registrar_incidencia_entrega", "proponer_reprogramacion"]
    pedido_id: PedidoId


class ResponderReprogramacionQuiebre(EntradaQuiebre):
    accion: Literal["aceptar_reprogramacion", "rechazar_reprogramacion"]
    pedido_id: PedidoId
    propuesta_id: Identificador


class ValidarRutaQuiebre(EntradaQuiebre):
    accion: Literal["validar_ruta"]
    pedido_id: PedidoId
    ruta_id: RutaId


class CorregirRecepcionQuiebre(EntradaQuiebre):
    accion: Literal["corregir_recepcion"]
    recepcion_id: Identificador
    habilitadas: Annotated[int, Field(ge=0)]


ComandoQuiebre = Annotated[
    AccionComprasQuiebre | AccionPedidoQuiebre | ValidarRutaQuiebre
    | CorregirRecepcionQuiebre | ResponderReprogramacionQuiebre,
    Field(discriminator="accion"),
]


class RecepcionQuiebre(BaseModel):
    id: str
    oc_id: str
    sku: str
    bodega: Literal["A", "B"]
    recibidas: int
    habilitadas: int
    fecha_efectiva: datetime
    fecha_registro: datetime


class RutaQuiebre(BaseModel):
    id: RutaId
    cierre: datetime
    despacho_desde: datetime
    entrega_desde: datetime
    perdida_en: datetime | None = None


class CompromisoQuiebre(BaseModel):
    ruta_id: RutaId
    entrega_prevista: datetime
    cantidad: int
    decidido_por: str
    registrado_en: datetime
    aceptado_por: str | None = None


class PropuestaEntregaQuiebre(BaseModel):
    id: str
    ruta_id: RutaId
    propuesta_por: str
    propuesta_en: datetime


class PedidoQuiebre(BaseModel):
    id: PedidoId
    cantidad: int = 20
    solicitado_en: datetime
    entrega_solicitada: datetime
    estado: Literal["en_seguimiento", "comprometido", "en_revision", "despachado",
                    "incidencia_entrega", "entregado"] = "en_seguimiento"
    ruta_validada: RutaId | None = None
    propuesta_reprogramacion: PropuestaEntregaQuiebre | None = None
    compromisos: list[CompromisoQuiebre] = Field(default_factory=list)
    asignadas: int = 0
    despacho_en: datetime | None = None
    entrega_en: datetime | None = None
    avisos: int = 0

    @computed_field
    @property
    def entrega_a_tiempo(self) -> bool | None:
        return self.entrega_en <= self.entrega_solicitada if self.entrega_en is not None else None


class OfertaAlternoQuiebre(BaseModel):
    referencia: str = "ALT-01"
    cantidad: int = 10
    bodega: Literal["A"] = "A"
    sobrecosto_cop: int = 30_000
    vence_en: datetime
    llegada_prevista: datetime
    estado: Literal["disponible", "escalada", "aprobada", "rechazada", "vencida"] = "disponible"


class DetalleQuiebreSimulado(BaseModel):
    id: str
    variante: VarianteQuiebre
    reloj: datetime
    escenario_version: str
    politica_version: int
    politica_ids: tuple[str, ...]
    sku: str = "SKU-01"
    oc_id: str = "OC-01"
    bodega_destino: Literal["A"] = "A"
    cantidad_oc: int = 40
    fecha_esperada_original: datetime
    origen_alterno_oc_id: str | None = None
    contacto_proveedor_en: datetime | None = None
    evaluacion_alterno_en: datetime | None = None
    oferta_alterno: OfertaAlternoQuiebre | None = None
    proveedor_estimacion_incompleta: bool = False
    recepciones: dict[str, RecepcionQuiebre] = Field(default_factory=dict)
    avisos_duplicados: int = 0
    traslado_unidades: int = 0
    rutas: dict[RutaId, RutaQuiebre]
    pedidos: dict[PedidoId, PedidoQuiebre]

    @computed_field
    @property
    def saldo_oc(self) -> int:
        recibidas_en_destino = sum(
            r.recibidas for r in self.recepciones.values() if r.oc_id == self.oc_id and r.bodega == self.bodega_destino
        )
        return self.cantidad_oc - recibidas_en_destino - self.traslado_unidades

    @computed_field
    @property
    def estado_oc(self) -> Literal["retrasada", "recibida_parcialmente"]:
        return "retrasada" if self.saldo_oc == self.cantidad_oc else "recibida_parcialmente"

    @computed_field
    @property
    def sigue_retrasada(self) -> bool:
        return self.saldo_oc > 0

    @computed_field
    @property
    def saldo_habilitado(self) -> dict[str, int]:
        a = sum(r.habilitadas for r in self.recepciones.values() if r.bodega == "A")
        b = sum(r.habilitadas for r in self.recepciones.values() if r.bodega == "B")
        salidas = sum(p.cantidad for p in self.pedidos.values() if p.despacho_en is not None)
        return {"A": a + self.traslado_unidades - salidas, "B": b - self.traslado_unidades}

    @computed_field
    @property
    def saldo_asignable(self) -> dict[str, int]:
        saldo = self.saldo_habilitado
        saldo["A"] = max(0, saldo["A"] - sum(p.asignadas for p in self.pedidos.values()))
        return saldo


class CasoQuiebreSimulado(DetalleQuiebreSimulado):
    huellas_comandos: dict[str, str] = Field(default_factory=dict)
