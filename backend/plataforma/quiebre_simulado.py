"""Simulación operativa de la OC retrasada. Los usuarios declaran su rol de demo."""

from collections.abc import Callable
from datetime import datetime
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path

from conocimiento.catalogo import politicas_para
from contratos.api import Error
from contratos.quiebre_simulado import (
    AccionComprasQuiebre, AccionPedidoQuiebre, AvanceQuiebre, CasoQuiebreSimulado, ComandoQuiebre,
    CompromisoQuiebre, CorregirRecepcionQuiebre, DetalleQuiebreSimulado, OfertaAlternoQuiebre, PedidoQuiebre,
    PropuestaEntregaQuiebre, RecepcionQuiebre, ResponderReprogramacionQuiebre, RutaId, RutaQuiebre,
    ValidarRutaQuiebre, VarianteQuiebre,
)
from datos.quiebre_simulado import (
    FIN, HITOS, HORA_ESCENARIO, INICIO, LLEGA_ALTERNO, VENCE_ALTERNO, caso_sintetico, instante, pedido,
)
from plataforma.almacen import Almacen

POLITICA_PROVEEDORES = ("OPE-POL-007-PROV-001", "OPE-POL-007-PROV-002")
ROLES = {
    "contactar_proveedor": "compras",
    "escalar_bodega": "compras",
    "escalar_sobrecosto": "compras",
    "aprobar_sobrecosto": "gerencia",
    "rechazar_sobrecosto": "gerencia",
    "corregir_recepcion": "bodega",
    "validar_ruta": "logistica",
    "despachar": "logistica",
    "entregar": "logistica",
    "registrar_incidencia_entrega": "logistica",
    "avisar_cliente": "comercial",
    "escalar_compromiso": "comercial",
    "escalar_prioridad": "comercial",
    "comprometer": "comercial",
    "proponer_reprogramacion": "comercial",
    "aceptar_reprogramacion": "cliente",
    "rechazar_reprogramacion": "cliente",
}


def conflicto(codigo: str, mensaje: str) -> HTTPException:
    return HTTPException(409, (codigo, mensaje))


def nuevo_caso(caso_id: str, variante: VarianteQuiebre) -> CasoQuiebreSimulado:
    reglas = {r.id: r for r in politicas_para("inventario", INICIO.date())}
    if any(ref not in reglas for ref in POLITICA_PROVEEDORES):
        raise conflicto("politica_no_vigente", "Falta el procedimiento de atraso de OPE-POL-007 al corte")
    return caso_sintetico(caso_id, variante, reglas[POLITICA_PROVEEDORES[0]].version, POLITICA_PROVEEDORES)


class SimulacionQuiebre:
    def __init__(self, almacen: Almacen, registrar: Callable[[str, str, dict], None] | None = None):
        self.almacen = almacen
        self.registrar = registrar

    def obtener(self, caso_id: str) -> CasoQuiebreSimulado:
        caso = self.almacen.casos_quiebre_simulado.get(caso_id)
        if caso is None:
            raise HTTPException(404, ("caso_no_encontrado", "Abra primero una corrida de quiebre"))
        return caso

    def abrir(self, caso_id: str, variante: VarianteQuiebre) -> CasoQuiebreSimulado:
        existente = self.almacen.casos_quiebre_simulado.get(caso_id)
        if existente is not None:
            if existente.variante != variante:
                raise conflicto("variante_distinta", "Use otro identificador para una variante distinta")
            return existente
        caso = nuevo_caso(caso_id, variante)
        self.almacen.casos_quiebre_simulado[caso_id] = caso
        self._registrar(caso, "oc_retrasada", {
            "oc_id": caso.oc_id, "bodega": "A", "sku": caso.sku, "saldo_oc": caso.saldo_oc,
            "fecha_esperada_original": caso.fecha_esperada_original.isoformat(), "variante": variante,
            "escenario_version": caso.escenario_version, "politica_version": caso.politica_version,
            "politica_ids": list(caso.politica_ids), "pedido_id": "PED-01",
        })
        return caso

    def _registrar(self, caso: CasoQuiebreSimulado, tipo: str, datos: dict) -> None:
        evidencia = {"fecha_registro": caso.reloj.isoformat(), **datos}
        if self.registrar is not None:
            self.registrar(caso.id, tipo, evidencia)
        else:
            self.almacen.registrar(f"quiebre_simulado_{tipo}", f"QUIEBRE-SIM-{caso.id}", evidencia)

    def _recepcion(self, caso: CasoQuiebreSimulado, ref: str, oc: str, bodega: Literal["A", "B"],
                   recibidas: int, habilitadas: int, fecha_efectiva: datetime) -> None:
        recepcion = RecepcionQuiebre(
            id=ref, oc_id=oc, sku=caso.sku, bodega=bodega, recibidas=recibidas, habilitadas=habilitadas,
            fecha_efectiva=fecha_efectiva, fecha_registro=caso.reloj,
        )
        caso.recepciones[ref] = recepcion
        self._registrar(caso, "recepcion_verificada", {
            **recepcion.model_dump(mode="json"), "saldo_oc": caso.saldo_oc,
            "saldo_asignable": caso.saldo_asignable,
        })

    def _revisar_ruta(self, caso: CasoQuiebreSimulado, ruta_id: RutaId, motivo: str) -> None:
        for pedido_actual in caso.pedidos.values():
            if pedido_actual.estado == "comprometido" and pedido_actual.compromisos[-1].ruta_id == ruta_id:
                pedido_actual.estado = "en_revision"
                self._registrar(caso, "compromiso_en_revision", {
                    "pedido_id": pedido_actual.id, "ruta_id": ruta_id, "motivo": motivo,
                })

    def _hito(self, caso: CasoQuiebreSimulado, hito: str) -> None:
        match hito:
            case "estimacion_proveedor":
                caso.proveedor_estimacion_incompleta = True
                self._registrar(caso, hito, {
                    "oc_id": caso.oc_id, "mensaje": "Creo que mañana salen", "faltan": ["cantidad", "bodega"],
                })
            case "recepcion_a":
                self._recepcion(caso, "REC-A-01", caso.oc_id, "A", 12, 12, instante(1, 8))
            case "recepcion_b":
                self._recepcion(caso, "REC-B-01", caso.oc_id, "B", 8, 8, instante(1, 10))
            case "aviso_duplicado":
                caso.avisos_duplicados += 1
                self._registrar(caso, hito, {"recepcion_id": "REC-B-01", "saldo_asignable": caso.saldo_asignable})
            case "oferta_alterno":
                oferta = OfertaAlternoQuiebre(vence_en=VENCE_ALTERNO, llegada_prevista=LLEGA_ALTERNO)
                caso.oferta_alterno = oferta
                self._registrar(caso, hito, {
                    **oferta.model_dump(mode="json"), "sku": caso.sku, "requiere": "gerencia",
                })
            case "vence_oferta":
                if caso.oferta_alterno is not None and caso.oferta_alterno.estado in ("disponible", "escalada"):
                    caso.oferta_alterno.estado = "vencida"
                    self._registrar(caso, hito, {"referencia": caso.oferta_alterno.referencia})
            case "recepcion_alterno":
                if caso.origen_alterno_oc_id is not None:
                    self._recepcion(caso, "REC-ALT-01", caso.origen_alterno_oc_id, "A", 10, 8, caso.reloj)
            case "pedido_competidor":
                nuevo = pedido("PED-02", caso.reloj)
                caso.pedidos[nuevo.id] = nuevo
                self._registrar(caso, hito, nuevo.model_dump(mode="json"))
            case "cierre_ruta" | "cierre_ruta_recuperacion":
                ruta_id = "ruta_original" if hito == "cierre_ruta" else "ruta_recuperacion"
                self._registrar(caso, "ruta_cerrada", {"ruta_id": ruta_id})
            case "perdida_ventana":
                if caso.variante == "perdida_ventana":
                    caso.rutas["ruta_original"].perdida_en = caso.reloj
                    self._registrar(caso, hito, {"ruta_id": "ruta_original", "motivo": "Vehículo fuera de servicio"})
                    self._revisar_ruta(caso, "ruta_original", "Ventana logística perdida")
            case "fin_despacho_original" | "fin_despacho_recuperacion":
                ruta_id = "ruta_original" if hito == "fin_despacho_original" else "ruta_recuperacion"
                self._revisar_ruta(caso, ruta_id, "Terminó la ventana sin salida confirmada")
            case "traslado":
                # El traslado tardío usa las unidades de la OC original habilitadas en B.
                caso.traslado_unidades = caso.recepciones["REC-B-01"].habilitadas
                self._registrar(caso, hito, {
                    "recepcion_id": "REC-B-01", "origen": "B", "destino": "A", "unidades": caso.traslado_unidades,
                    "saldo_oc": caso.saldo_oc, "saldo_asignable": caso.saldo_asignable,
                })

    def avanzar(self, caso: CasoQuiebreSimulado, hasta: datetime) -> None:
        if not caso.reloj <= hasta <= FIN:
            raise conflicto("fuera_de_rango", f"Avance desde el reloj vigente hasta {FIN.isoformat()}")
        if caso.reloj == hasta:
            return
        hasta = hasta.astimezone(HORA_ESCENARIO)
        desde = caso.reloj
        for momento, hito in HITOS:
            if desde < momento <= hasta:
                caso.reloj = momento
                self._hito(caso, hito)
        caso.reloj = hasta
        self._registrar(caso, "reloj_avanzado", {"desde": desde.isoformat()})

    def _compras(self, caso: CasoQuiebreSimulado, evento: AccionComprasQuiebre) -> dict:
        match evento.accion:
            case "contactar_proveedor":
                if caso.contacto_proveedor_en is not None:
                    raise conflicto("contacto_registrado", "Ya se registró el contacto por el atraso")
                caso.contacto_proveedor_en = caso.reloj
                return {"oc_id": caso.oc_id, "mismo_dia": caso.reloj.date() == INICIO.date()}
            case "escalar_bodega":
                if "REC-B-01" not in caso.recepciones or caso.reloj >= instante(3, 13):
                    raise conflicto("sin_discrepancia_abierta", "La recepción en B no está pendiente de traslado")
                return {"destinatario": "bodega", "recepcion_id": "REC-B-01", "bodega_esperada": "A"}
        oferta = caso.oferta_alterno
        if oferta is None or caso.reloj >= oferta.vence_en:
            raise conflicto("oferta_fuera_de_vigencia", "El alterno aún no está disponible o ya cerró su oferta")
        if evento.accion == "escalar_sobrecosto":
            if oferta.estado != "disponible":
                raise conflicto("oferta_ya_revisada", "La oferta ya fue elevada o decidida")
            oferta.estado = "escalada"
            caso.evaluacion_alterno_en = caso.reloj
            return {"destinatario": "gerencia", "oferta": oferta.model_dump(mode="json"),
                    "faltante_pedido": max(0, caso.pedidos["PED-01"].cantidad - caso.saldo_asignable["A"]),
                    "traslado_previsto_en": instante(3, 13).isoformat()}
        if oferta.estado != "escalada":
            raise conflicto("oferta_no_escalada", "Gerencia requiere una solicitud pendiente de Compras")
        if evento.accion == "aprobar_sobrecosto":
            oferta.estado = "aprobada"
            caso.origen_alterno_oc_id = "OC-ALT-01"
        else:
            oferta.estado = "rechazada"
        return {"referencia": oferta.referencia, "sobrecosto_cop": oferta.sobrecosto_cop,
                "oc_alterno_id": caso.origen_alterno_oc_id}

    def _corregir(self, caso: CasoQuiebreSimulado, evento: CorregirRecepcionQuiebre) -> dict:
        recepcion = caso.recepciones.get(evento.recepcion_id)
        if recepcion is None:
            raise conflicto("recepcion_no_encontrada", "Seleccione un movimiento ya verificado")
        if recepcion.id == "REC-B-01" and caso.reloj >= instante(3, 13):
            raise conflicto("recepcion_ya_trasladada", "La corrección requiere reconciliar el traslado confirmado")
        anterior = recepcion.habilitadas
        if evento.habilitadas > recepcion.recibidas:
            raise conflicto("cantidad_invalida", "La cantidad habilitada supera la recepción física")
        if evento.habilitadas == anterior:
            raise conflicto("sin_cambio", "La cantidad habilitada ya coincide con la recepción")
        recepcion.habilitadas = evento.habilitadas
        saldo = caso.saldo_habilitado[recepcion.bodega]
        if saldo < 0:
            raise conflicto("salida_ya_registrada", "La corrección requiere reconciliar un despacho ya confirmado")
        if recepcion.bodega == "A" and saldo < sum(p.asignadas for p in caso.pedidos.values()):
            for p in caso.pedidos.values():
                if p.asignadas and p.estado == "comprometido":
                    p.estado = "en_revision"
                    self._registrar(caso, "compromiso_en_revision", {
                        "pedido_id": p.id, "recepcion_id": recepcion.id, "motivo": "Faltante tras corregir la recepción",
                    })
        return {"recepcion_id": recepcion.id, "bodega": recepcion.bodega, "habilitadas_antes": anterior,
                "habilitadas": recepcion.habilitadas, "saldo_habilitado": caso.saldo_habilitado}

    def _ruta_vigente(self, caso: CasoQuiebreSimulado, ruta: RutaQuiebre) -> None:
        if ruta.perdida_en is not None or caso.reloj >= ruta.cierre:
            raise conflicto("ruta_no_vigente", "Logística necesita una ruta disponible y anterior a su cierre")
        if ruta.id == "ruta_recuperacion" and caso.reloj < instante(3, 13):
            raise conflicto("ruta_no_disponible", "La ruta de recuperación se habilita el día 3 a las 13:00")

    def _validar_asignacion(self, caso: CasoQuiebreSimulado, actual: PedidoQuiebre, ruta: RutaQuiebre) -> None:
        self._ruta_vigente(caso, ruta)
        asignadas_otros = sum(p.asignadas for p in caso.pedidos.values() if p.id != actual.id)
        if caso.saldo_habilitado["A"] - asignadas_otros < actual.cantidad:
            raise conflicto("saldo_insuficiente", "La bodega A no tiene unidades asignables para el pedido completo")
        if actual.asignadas:
            return
        pendientes = [p for p in caso.pedidos.values() if p.estado == "en_seguimiento"]
        primero = min(pendientes, key=lambda p: (p.entrega_solicitada, p.solicitado_en), default=None)
        if primero is not None and primero.id != actual.id:
            raise conflicto("pedido_con_prioridad", f"{primero.id} tiene prioridad para el saldo disponible")

    def _comprometer(self, caso: CasoQuiebreSimulado, actual: PedidoQuiebre, ruta: RutaQuiebre,
                     decidido_por: str, aceptado_por: str | None = None) -> dict:
        self._validar_asignacion(caso, actual, ruta)
        compromiso = CompromisoQuiebre(
            ruta_id=ruta.id, entrega_prevista=ruta.entrega_desde, cantidad=actual.cantidad,
            decidido_por=decidido_por, registrado_en=caso.reloj, aceptado_por=aceptado_por,
        )
        actual.compromisos.append(compromiso)
        actual.estado = "comprometido"
        actual.asignadas = actual.cantidad
        actual.propuesta_reprogramacion = None
        return {**compromiso.model_dump(mode="json"), "saldo_asignable": caso.saldo_asignable}

    def _pedido(self, caso: CasoQuiebreSimulado,
                evento: AccionPedidoQuiebre | ValidarRutaQuiebre | ResponderReprogramacionQuiebre) -> dict:
        actual = caso.pedidos.get(evento.pedido_id)
        if actual is None:
            raise conflicto("pedido_no_disponible", "El pedido aún no se ha registrado en esta corrida")
        if isinstance(evento, ValidarRutaQuiebre):
            if actual.estado not in ("en_seguimiento", "en_revision"):
                raise conflicto("pedido_no_revisable", "Seleccione un pedido en seguimiento o revisión")
            ruta = caso.rutas[evento.ruta_id]
            self._ruta_vigente(caso, ruta)
            actual.ruta_validada = ruta.id
            return ruta.model_dump(mode="json")
        match evento.accion:
            case "avisar_cliente":
                if actual.estado not in ("en_seguimiento", "en_revision", "incidencia_entrega"):
                    raise conflicto("sin_seguimiento_abierto", "El pedido no está pendiente de una comunicación de riesgo")
                actual.avisos += 1
            case "escalar_compromiso":
                if actual.estado not in ("en_seguimiento", "en_revision", "incidencia_entrega"):
                    raise conflicto("sin_revision", "No hay una entrega pendiente de revisión")
                return {"destinatario": "responsable_comercial", "estado": actual.estado,
                        "asignadas": actual.asignadas, "cierre_original": caso.rutas["ruta_original"].cierre.isoformat()}
            case "escalar_prioridad":
                if actual.estado != "en_seguimiento" or "PED-02" not in caso.pedidos:
                    raise conflicto("sin_competencia", "Se requiere un pedido pendiente que compita por el saldo")
                return {"destinatario": "responsable_comercial", "saldo_asignable": caso.saldo_asignable}
            case "comprometer" | "proponer_reprogramacion":
                if actual.estado not in ("en_seguimiento", "en_revision") or actual.ruta_validada is None:
                    raise conflicto("falta_ruta_validada", "El pedido requiere una ruta validada por Logística")
                ruta = caso.rutas[actual.ruta_validada]
                if evento.accion == "comprometer":
                    if actual.compromisos or ruta.entrega_desde > actual.entrega_solicitada:
                        raise conflicto("requiere_acuerdo_cliente", "Registre una propuesta y la respuesta del cliente")
                    return self._comprometer(caso, actual, ruta, evento.usuario)
                self._validar_asignacion(caso, actual, ruta)
                actual.propuesta_reprogramacion = PropuestaEntregaQuiebre(
                    id=evento.id_evento, ruta_id=ruta.id, propuesta_por=evento.usuario, propuesta_en=caso.reloj,
                )
                return actual.propuesta_reprogramacion.model_dump(mode="json")
            case "aceptar_reprogramacion" | "rechazar_reprogramacion":
                propuesta = actual.propuesta_reprogramacion
                if (propuesta is None or propuesta.id != evento.propuesta_id
                        or actual.estado not in ("en_seguimiento", "en_revision")):
                    raise conflicto("propuesta_no_vigente", "Seleccione la propuesta comercial pendiente")
                if evento.accion == "rechazar_reprogramacion":
                    actual.propuesta_reprogramacion = None
                    return propuesta.model_dump(mode="json")
                if actual.ruta_validada != propuesta.ruta_id:
                    raise conflicto("ruta_no_vigente", "La propuesta requiere la ruta validada")
                return {"propuesta_id": propuesta.id, **self._comprometer(
                    caso, actual, caso.rutas[propuesta.ruta_id], propuesta.propuesta_por, evento.usuario,
                )}
            case "despachar":
                if actual.estado != "comprometido":
                    raise conflicto("sin_compromiso_vigente", "El despacho requiere un compromiso vigente")
                ruta = caso.rutas[actual.compromisos[-1].ruta_id]
                if ruta.perdida_en is not None or not ruta.despacho_desde <= caso.reloj < ruta.entrega_desde:
                    raise conflicto("fuera_de_ventana", "La salida no corresponde a la ventana de despacho")
                if caso.saldo_habilitado["A"] < actual.asignadas:
                    raise conflicto("saldo_insuficiente", "Reconcilie las unidades asignadas antes de despachar")
                actual.asignadas = 0
                actual.despacho_en = caso.reloj
                actual.estado = "despachado"
                return {"bodega": "A", "unidades": actual.cantidad, "saldo_habilitado": caso.saldo_habilitado}
            case "registrar_incidencia_entrega":
                if actual.estado != "despachado":
                    raise conflicto("sin_despacho", "Registre la salida antes de una incidencia de entrega")
                actual.estado = "incidencia_entrega"
            case "entregar":
                if actual.estado not in ("despachado", "incidencia_entrega"):
                    raise conflicto("sin_despacho", "La constancia de entrega requiere una salida registrada")
                actual.entrega_en = caso.reloj
                actual.estado = "entregado"
                return {"entrega_en": caso.reloj.isoformat(), "a_tiempo": caso.reloj <= actual.entrega_solicitada}
        return {}

    def procesar(self, caso: CasoQuiebreSimulado, evento: ComandoQuiebre) -> None:
        if evento.rol != ROLES[evento.accion]:
            raise HTTPException(403, ("rol_no_autorizado", f"Esta operación corresponde a {ROLES[evento.accion]}"))
        huella = sha256(evento.model_dump_json().encode()).hexdigest()
        previa = caso.huellas_comandos.get(evento.id_evento)
        if previa is not None:
            if previa != huella:
                raise conflicto("identidad_en_conflicto", "El identificador ya corresponde a otro evento")
            return
        if isinstance(evento, AccionComprasQuiebre):
            efecto = self._compras(caso, evento)
        elif isinstance(evento, CorregirRecepcionQuiebre):
            efecto = self._corregir(caso, evento)
        else:
            efecto = {"pedido_id": evento.pedido_id, **self._pedido(caso, evento)}
        caso.huellas_comandos[evento.id_evento] = huella
        self._registrar(caso, evento.accion, {
            "id_evento": evento.id_evento, "usuario": evento.usuario, "rol": evento.rol,
            "motivo": evento.motivo, **efecto,
        })


CasoId = Annotated[str, Path(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")]


def crear_router(almacen: Almacen) -> APIRouter:
    router = APIRouter(prefix="/simulacion/quiebre", tags=["Simulación de quiebre"],
                       responses={codigo: {"model": Error} for codigo in (403, 404, 409, 422)})
    simulacion = SimulacionQuiebre(almacen)

    @router.post("/{caso_id}/abrir", response_model=DetalleQuiebreSimulado)
    def abrir_quiebre(caso_id: CasoId, variante: VarianteQuiebre = "normal"):
        """Abra una corrida al cierre del día esperado de la OC."""
        with almacen.transaccion():
            return simulacion.abrir(caso_id, variante).model_copy(deep=True)

    @router.get("/{caso_id}", response_model=DetalleQuiebreSimulado)
    def detalle_quiebre(caso_id: CasoId):
        """Consulte órdenes, recepciones, saldo, rutas y compromisos al reloj de la corrida."""
        with almacen.transaccion():
            return simulacion.obtener(caso_id).model_copy(deep=True)

    @router.post("/{caso_id}/avanzar", response_model=DetalleQuiebreSimulado)
    def avanzar_quiebre(caso_id: CasoId, entrada: AvanceQuiebre):
        """Avance al instante indicado y materialice los hechos programados hasta ese corte."""
        with almacen.transaccion():
            caso = simulacion.obtener(caso_id)
            simulacion.avanzar(caso, entrada.hasta)
            return caso.model_copy(deep=True)

    @router.post("/{caso_id}/eventos", response_model=DetalleQuiebreSimulado)
    def evento_quiebre(caso_id: CasoId, evento: ComandoQuiebre):
        """Registre una operación de negocio con actor, motivo e identidad para el reintento."""
        with almacen.transaccion():
            caso = simulacion.obtener(caso_id)
            simulacion.procesar(caso, evento)
            return caso.model_copy(deep=True)

    return router
