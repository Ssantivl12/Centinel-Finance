"""Gestión transaccional del pedido y el expediente de Cartera de la demo."""

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException

from conocimiento.catalogo import PoliticaInvalida
from contratos.api import Error
from contratos.cartera_simulada import (
    AvisoCarteraSimulada, BloqueoDespachoSimulado, CasoCarteraSimulada, ComandoCartera, ConfirmarPedidoCartera,
    DetalleCarteraSimulada, EpisodioCarteraSimulada, EstadoFinancieroSimulado, Identificador, IntentoPedidoCartera,
    LevantarBloqueoCartera, PagoCarteraSimulada, PedidoCarteraSimulada, PrepararPedidoCartera, RegistrarFacturaCartera,
    RegistrarFuenteCartera, RegistrarPagoCartera, RevisionAvisoPagoCartera, RevisionObservacionCartera,
    RevisarAvisoPagoCartera, RevisarObservacionCartera,
)
from datos.cartera_simulada import (
    DIAS_OBSERVACION, DIAS_REVISION, FACTURAS_PUNTUALES, ReglasCarteraSimulada, acredita_tramo_alto, caso_sintetico,
    detectar_pago_mas_lento, evaluar_cartera, facturas_liquidadas, fuente_disponible, reglas_cartera,
)
from plataforma.almacen import Almacen

ERRORES = {codigo: {"model": Error} for codigo in (403, 404, 409, 422, 503)}
EPISODIOS_ABIERTOS = {"mora_activa", "en_observacion"}


def conflicto(codigo: str, mensaje: str) -> HTTPException:
    return HTTPException(409, (codigo, mensaje))


def _reglas(corte: date) -> ReglasCarteraSimulada | None:
    try:
        return reglas_cartera(corte)
    except (FileNotFoundError, PoliticaInvalida) as exc:
        raise HTTPException(503, ("politica_no_disponible", "Falta la política vigente de Cartera")) from exc


class SimulacionCartera:
    def __init__(self, almacen: Almacen):
        self.almacen = almacen

    @property
    def hoy(self) -> date:
        return self.almacen.fecha_simulada

    def obtener(self, ident: str) -> CasoCarteraSimulada:
        caso = self.almacen.casos_cartera_simulada.get(ident)
        if caso is None:
            raise HTTPException(404, ("caso_no_abierto", "Abra un caso sintético de Cartera"))
        return caso

    def abrir(self, ident: str) -> DetalleCarteraSimulada:
        if caso := self.almacen.casos_cartera_simulada.get(ident):
            return self.detalle(caso)
        if self.hoy < date(2026, 4, 10):
            raise conflicto("corte_anterior_al_caso", "La factura de la simulación vence el 10 de abril de 2026")
        caso = caso_sintetico(ident, self.hoy)
        self.almacen.casos_cartera_simulada[ident] = caso
        self._registrar(caso, "abierto", {"fecha": str(self.hoy)})
        self._actualizar(caso, self.hoy, _reglas(self.hoy))
        return self.detalle(caso)

    def _registrar(self, caso: CasoCarteraSimulada, evento: str, evidencia: dict) -> None:
        self.almacen.registrar(f"cartera_simulada_{evento}", f"CARTERA-SIM-{caso.id}", evidencia)

    @staticmethod
    def _bloqueo(caso: CasoCarteraSimulada) -> BloqueoDespachoSimulado | None:
        if caso.bloqueos and caso.bloqueos[-1].levantado_en is None:
            return caso.bloqueos[-1]
        return None

    def detalle(self, caso: CasoCarteraSimulada, intento: IntentoPedidoCartera | None = None) -> DetalleCarteraSimulada:
        return DetalleCarteraSimulada(
            caso=caso, condicion_actual=evaluar_cartera(caso, self.hoy, self.hoy, _reglas(self.hoy)),
            bloqueo_aplicado=self._bloqueo(caso) is not None, resultado_intento=intento,
        ).model_copy(deep=True)

    def avanzar(self, inicio: date, fin: date) -> None:
        if not self.almacen.casos_cartera_simulada:
            return
        for dias in range(1, (fin - inicio).days + 1):
            corte = inicio + timedelta(days=dias)
            reglas = _reglas(corte)
            for caso in self.almacen.casos_cartera_simulada.values():
                self._actualizar(caso, corte, reglas)

    def _actualizar(self, caso: CasoCarteraSimulada, corte: date, reglas: ReglasCarteraSimulada | None) -> None:
        estado = evaluar_cartera(caso, corte, corte, reglas)
        if estado.condicion == "indeterminada":
            return
        if estado.condicion == "despacho_bloqueado" and self._bloqueo(caso) is None:
            bloqueo = BloqueoDespachoSimulado(aplicado_en=corte)
            caso.bloqueos.append(bloqueo)
            self._registrar(caso, "bloqueo_aplicado", estado.model_dump(mode="json"))

        episodio = caso.episodios[-1] if caso.episodios else None
        dias = estado.dias_vencidos
        if episodio is None or episodio.estado not in EPISODIOS_ABIERTOS:
            if dias >= reglas.minimo_contado:
                desde = max(corte - timedelta(days=dias - reglas.minimo_contado), reglas.contado.vigente_desde)
                nuevo = EpisodioCarteraSimulada(numero=len(caso.episodios) + 1, estado="mora_activa",
                                                tramo_alto_desde=desde, abierto_en=corte, max_dias_observados=dias)
                caso.episodios.append(nuevo)
                self._registrar(caso, "episodio_abierto", nuevo.model_dump(mode="json"))
            return

        episodio.max_dias_observados = max(episodio.max_dias_observados, dias)
        if estado.saldo_vencido_cop:
            if episodio.estado == "en_observacion":
                episodio.estado = "mora_activa"
                self._registrar(caso, "mora_recurrente", {
                    "episodio": episodio.numero, **estado.model_dump(mode="json"),
                })
            return

        if episodio.estado == "mora_activa":
            if not acredita_tramo_alto(caso, episodio, corte, reglas):
                self._cerrar_episodio(caso, episodio, corte, "rectificado")
                return
            episodio.estado = "en_observacion"
            episodio.observacion_desde = corte
            episodio.ciclo_observacion += 1
            episodio.facturas_puntuales = []
            episodio.revision = None
            self._registrar(caso, "observacion_iniciada", {
                "episodio": episodio.numero, "ciclo": episodio.ciclo_observacion, **estado.model_dump(mode="json"),
            })
        self._observar(caso, episodio, corte, reglas)

    def _observar(self, caso: CasoCarteraSimulada, episodio: EpisodioCarteraSimulada, corte: date,
                  reglas: ReglasCarteraSimulada) -> None:
        liquidadas = facturas_liquidadas(caso, corte)
        desde = episodio.observacion_desde
        episodio.facturas_puntuales = sorted(
            factura.factura_id for factura, pago in liquidadas if desde < factura.vencimiento and desde <= pago <= factura.vencimiento
        )
        avisados = {a.tipo for a in episodio.avisos if a.ciclo == episodio.ciclo_observacion}
        if "pago_mas_lento" not in avisados:
            aviso = detectar_pago_mas_lento(liquidadas, episodio, corte, reglas.aumento_pago_pct)
            if aviso:
                self._aviso(caso, episodio, aviso)
        dias = (corte - desde).days
        if dias >= DIAS_OBSERVACION and len(episodio.facturas_puntuales) >= FACTURAS_PUNTUALES:
            self._cerrar_episodio(caso, episodio, corte, "regularizado")
        elif dias >= DIAS_REVISION and "evidencia_insuficiente_60_dias" not in avisados:
            self._aviso(caso, episodio, AvisoCarteraSimulada(
                tipo="evidencia_insuficiente_60_dias", fecha=corte, ciclo=episodio.ciclo_observacion,
                facturas=episodio.facturas_puntuales,
            ))

    def _aviso(self, caso: CasoCarteraSimulada, episodio: EpisodioCarteraSimulada, aviso: AvisoCarteraSimulada) -> None:
        episodio.avisos.append(aviso)
        self._registrar(caso, "aviso", {"episodio": episodio.numero, **aviso.model_dump(mode="json")})

    def _cerrar_episodio(self, caso: CasoCarteraSimulada, episodio: EpisodioCarteraSimulada,
                        corte: date, estado) -> None:
        episodio.estado = estado
        episodio.cerrado_en = corte
        self._registrar(caso, "episodio_cerrado", episodio.model_dump(mode="json"))

    def _preparar(self, caso: CasoCarteraSimulada, evento: PrepararPedidoCartera) -> None:
        pedido = caso.pedido
        if pedido is None:
            if evento.version is not None:
                raise conflicto("version_obsoleta", "El pedido aún no tiene versión")
            pedido = caso.pedido = PedidoCarteraSimulada(versiones=[evento.terminos])
        else:
            if pedido.confirmado:
                raise conflicto("pedido_confirmado", "El pedido ya tiene un compromiso registrado")
            if evento.version is None and pedido.versiones == [evento.terminos]:
                return
            if evento.version != len(pedido.versiones):
                raise conflicto("version_obsoleta", "Revise la versión vigente del pedido")
            if pedido.versiones[-1] == evento.terminos:
                return
            pedido.versiones.append(evento.terminos)
        self._registrar(caso, "pedido_preparado", {
            "version": len(pedido.versiones), "usuario": evento.usuario, **evento.terminos.model_dump(mode="json"),
        })

    def _confirmar(self, caso: CasoCarteraSimulada, evento: ConfirmarPedidoCartera) -> IntentoPedidoCartera:
        pedido = caso.pedido
        if pedido is None:
            raise conflicto("pedido_no_preparado", "Prepare el pedido antes de confirmar")
        if intento := pedido.intentos.get(evento.intento_id):
            if (intento.version, intento.usuario) != (evento.version, evento.usuario):
                raise conflicto("identificador_reutilizado", "El intento ya identifica otra operación")
            return intento
        if pedido.confirmado:
            raise conflicto("pedido_confirmado", "El pedido ya tiene un compromiso registrado")
        if evento.version != len(pedido.versiones):
            raise conflicto("version_obsoleta", "Revise la versión vigente del pedido")
        estado = evaluar_cartera(caso, self.hoy, self.hoy, _reglas(self.hoy))
        terminos = pedido.versiones[-1]
        exposicion = None
        if estado.condicion == "indeterminada":
            resultado = "indeterminado"
        elif self._bloqueo(caso) or estado.condicion == "despacho_bloqueado":
            resultado = "revision_despacho"
        elif terminos.forma_pago == "credito":
            exposicion = estado.saldo_abierto_cop + terminos.importe_con_iva_cop
            if estado.condicion == "solo_contado":
                resultado = "solo_contado"
            else:
                resultado = "confirmado" if exposicion <= estado.cupo_cop else "cupo_excedido"
        else:
            resultado = "confirmado" if terminos.constancia_contado else "aceptacion_contado_pendiente"
        intento = IntentoPedidoCartera(
            intento_id=evento.intento_id, version=evento.version, usuario=evento.usuario,
            resultado=resultado, evaluacion=estado, exposicion_cop=exposicion,
        )
        pedido.intentos[evento.intento_id] = intento
        if resultado == "confirmado":
            pedido.confirmado = intento
        self._registrar(caso, "intento_confirmar", intento.model_dump(mode="json"))
        return intento

    def _factura(self, caso: CasoCarteraSimulada, evento: RegistrarFacturaCartera) -> None:
        factura = evento.factura
        if anterior := caso.facturas.get(factura.factura_id):
            if anterior == factura:
                return
            raise conflicto("identificador_reutilizado", "La factura ya está registrada con otros datos")
        if factura.emision > self.hoy:
            raise conflicto("hecho_futuro", "La factura debe estar emitida al corte")
        caso.facturas[factura.factura_id] = factura
        caso.facturas_registradas[factura.factura_id] = self.hoy
        self._registrar(caso, "factura", {"fecha_registro": str(self.hoy), "usuario": evento.usuario,
                                        **factura.model_dump(mode="json")})

    def _pago(self, caso: CasoCarteraSimulada, evento: RegistrarPagoCartera) -> None:
        datos = evento.pago
        pago = caso.pagos.get(datos.pago_id)
        if pago and pago.datos != datos:
            raise conflicto("identificador_reutilizado", "El pago ya está registrado con otros datos")
        factura = caso.facturas.get(datos.factura_id)
        if factura is None or not factura.emision <= datos.fecha_efectiva <= self.hoy:
            raise conflicto("fecha_o_factura_invalida", "El pago debe vincularse a una factura del caso y ser efectivo al corte")
        verificar = evento.accion == "verificar_pago"
        if pago and (pago.verificado_en is not None or not verificar):
            return
        if verificar:
            aplicado = sum(p.datos.importe_cop for p in caso.pagos.values()
                           if p.datos.factura_id == datos.factura_id and p.verificado_en is not None)
            if aplicado + datos.importe_cop > factura.importe_cop:
                raise conflicto("pago_supera_factura", "El importe superaría el saldo imputable a la factura")
        if pago is None:
            pago = caso.pagos[datos.pago_id] = PagoCarteraSimulada(datos=datos, informado_en=self.hoy)
        if verificar:
            pago.verificado_en = self.hoy
            pago.verificado_por = evento.usuario
        self._registrar(caso, evento.accion, {"usuario": evento.usuario, **pago.model_dump(mode="json")})

    def _revision(self, caso: CasoCarteraSimulada, evento: RevisarObservacionCartera) -> None:
        episodio = caso.episodios[-1] if caso.episodios else None
        if episodio and (revision := episodio.revision) and (revision.decision, revision.usuario, revision.motivo) == (
            evento.decision, evento.usuario, evento.motivo
        ):
            return
        if not episodio or episodio.estado != "en_observacion" or not any(
            a.ciclo == episodio.ciclo_observacion and a.tipo == "evidencia_insuficiente_60_dias" for a in episodio.avisos
        ):
            raise conflicto("revision_no_pendiente", "La observación aún no requiere revisión por falta de evidencia")
        episodio.revision = RevisionObservacionCartera(
            decision=evento.decision, usuario=evento.usuario, motivo=evento.motivo, fecha=self.hoy,
        )
        self._registrar(caso, "observacion_revisada", {
            "episodio": episodio.numero, **episodio.revision.model_dump(mode="json"),
        })
        if evento.decision == "archivar_sin_evidencia":
            self._cerrar_episodio(caso, episodio, self.hoy, "cerrado_sin_evidencia")

    def _levantar(self, caso: CasoCarteraSimulada, evento: LevantarBloqueoCartera) -> None:
        bloqueo = self._bloqueo(caso)
        if bloqueo is None:
            raise conflicto("bloqueo_no_aplicado", "El caso no tiene un bloqueo operativo pendiente")
        estado = evaluar_cartera(caso, self.hoy, self.hoy, _reglas(self.hoy))
        if estado.condicion in ("despacho_bloqueado", "indeterminada"):
            raise conflicto("bloqueo_no_levantable", "Verifique que desapareció el fundamento del bloqueo")
        bloqueo.levantado_en, bloqueo.levantado_por, bloqueo.motivo = self.hoy, evento.usuario, evento.motivo
        self._registrar(caso, "bloqueo_levantado", bloqueo.model_dump(mode="json"))

    def _revisar_pago_lento(self, caso: CasoCarteraSimulada, evento: RevisarAvisoPagoCartera) -> None:
        if evento.episodio > len(caso.episodios):
            raise conflicto("aviso_no_encontrado", "Seleccione un episodio con aviso de pago más lento")
        episodio = caso.episodios[evento.episodio - 1]
        aviso = next((a for a in episodio.avisos if a.tipo == "pago_mas_lento" and a.ciclo == evento.ciclo), None)
        if aviso is None:
            raise conflicto("aviso_no_encontrado", "Ese ciclo no tiene un aviso de pago más lento")
        if aviso.revision and (aviso.revision.resultado, aviso.revision.usuario, aviso.revision.motivo) == (
            evento.resultado, evento.usuario, evento.motivo
        ):
            return
        aviso.revision = RevisionAvisoPagoCartera(
            resultado=evento.resultado, usuario=evento.usuario, motivo=evento.motivo, fecha=self.hoy,
        )
        self._registrar(caso, "aviso_pago_revisado", {
            "episodio": episodio.numero, "ciclo": aviso.ciclo, **aviso.revision.model_dump(mode="json"),
        })

    def procesar(self, caso: CasoCarteraSimulada, evento: ComandoCartera) -> DetalleCarteraSimulada:
        accion = evento.accion
        autoridades = {
            "preparar": "comercial", "confirmar": "comercial", "informar_pago": "comercial",
            "verificar_pago": "cartera", "registrar_factura": "cartera", "registrar_fuente": "cartera",
            "revisar_observacion": "cartera", "revisar_aviso_pago": "cartera",
            "levantar_bloqueo": "direccion_financiera",
        }
        if evento.rol != autoridades[accion]:
            raise HTTPException(403, ("rol_no_permitido", f"La operación corresponde a {autoridades[accion]}"))
        if isinstance(evento, ConfirmarPedidoCartera):
            return self.detalle(caso, self._confirmar(caso, evento))
        if isinstance(evento, PrepararPedidoCartera):
            self._preparar(caso, evento)
        elif isinstance(evento, RegistrarFacturaCartera):
            self._factura(caso, evento)
        elif isinstance(evento, RegistrarPagoCartera):
            self._pago(caso, evento)
        elif isinstance(evento, RegistrarFuenteCartera):
            if evento.disponible != fuente_disponible(caso, self.hoy):
                caso.disponibilidad[self.hoy] = evento.disponible
                self._registrar(caso, "fuente", {"fecha": str(self.hoy), **evento.model_dump(mode="json")})
        elif isinstance(evento, RevisarObservacionCartera):
            self._revision(caso, evento)
        elif isinstance(evento, RevisarAvisoPagoCartera):
            self._revisar_pago_lento(caso, evento)
        else:
            self._levantar(caso, evento)
        self._actualizar(caso, self.hoy, _reglas(self.hoy))
        return self.detalle(caso)


def crear_router(almacen: Almacen) -> APIRouter:
    router = APIRouter(prefix="/simulacion/cartera", tags=["Simulación de Cartera"], responses=ERRORES)
    simulacion = SimulacionCartera(almacen)

    @router.post("/{caso_id}/abrir", response_model=DetalleCarteraSimulada)
    def abrir_cartera_simulada(caso_id: Identificador) -> DetalleCarteraSimulada:
        with almacen.transaccion():
            return simulacion.abrir(caso_id)

    @router.get("/{caso_id}", response_model=DetalleCarteraSimulada)
    def detalle_cartera_simulada(caso_id: Identificador) -> DetalleCarteraSimulada:
        with almacen.transaccion():
            return simulacion.detalle(simulacion.obtener(caso_id))

    @router.get("/{caso_id}/condicion", response_model=EstadoFinancieroSimulado)
    def condicion_cartera_simulada(caso_id: Identificador, corte: date, conocido_en: date | None = None) -> EstadoFinancieroSimulado:
        with almacen.transaccion():
            conocido = conocido_en or simulacion.hoy
            if not corte <= conocido <= simulacion.hoy:
                raise HTTPException(422, ("corte_invalido", "El corte debe preceder al límite de conocimiento y al reloj"))
            return evaluar_cartera(simulacion.obtener(caso_id), corte, conocido, _reglas(corte))

    @router.post("/{caso_id}/eventos", response_model=DetalleCarteraSimulada)
    def evento_cartera_simulada(caso_id: Identificador, evento: Annotated[ComandoCartera, Body(discriminator="accion")]) -> DetalleCarteraSimulada:
        with almacen.transaccion():
            return simulacion.procesar(simulacion.obtener(caso_id), evento)

    return router
