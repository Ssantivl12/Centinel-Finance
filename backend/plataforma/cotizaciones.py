"""Simulación de cotizaciones bajo COM-POL-002."""

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException

from contratos.api import Error
from contratos.cotizaciones import (
    ActorCotizaciones, ComandoCotizacion, CotizacionSimulada, DatosCotizacion, DetalleCotizacionSimulada,
    EstadoVendedorCotizaciones, EtapaComercial, EvaluacionCotizacion, Identificador, IncidenciaCotizacion,
    LevantarRestriccion, PrepararCotizacion, RectificarCotizacion, RegistrarEtapa, ResolverCompromiso,
    ResolverRevision, RestriccionCotizaciones, ResultadoCotizacionSimulada, RevisionCotizacion,
    TratamientoCompromiso,
)
from datos.cotizaciones import evaluar_cotizacion
from datos.descuentos import reglas
from plataforma.almacen import Almacen

ETAPAS = ("enviada", "aceptada", "venta_registrada")
INCUMPLIMIENTOS = {"fuera_de_politica", "requiere_autorizacion"}
ERRORES = {codigo: {"model": Error} for codigo in (403, 404, 409, 422)}


def conflicto(codigo: str, mensaje: str) -> HTTPException:
    return HTTPException(409, (codigo, mensaje))


class SimulacionCotizaciones:
    def __init__(self, almacen: Almacen):
        self.almacen = almacen

    @property
    def hoy(self) -> date:
        return self.almacen.fecha_simulada

    def obtener(self, ident: str) -> CotizacionSimulada:
        cotizacion = self.almacen.cotizaciones.get(ident)
        if cotizacion is None:
            raise HTTPException(404, ("cotizacion_no_encontrada", f"No existe la cotización {ident}"))
        return cotizacion

    def restriccion(self, vendedor: str) -> RestriccionCotizaciones:
        return self.almacen.restricciones_cotizaciones.get(vendedor, RestriccionCotizaciones(vendedor_id=vendedor))

    def estado_vendedor(self, vendedor: str) -> EstadoVendedorCotizaciones:
        semanas = {
            i.fecha_hecho - timedelta(days=i.fecha_hecho.weekday())
            for cotizacion in self.almacen.cotizaciones.values() if cotizacion.vendedor_id == vendedor
            for i in cotizacion.incidencias if i.vigente
        }
        return EstadoVendedorCotizaciones(restriccion=self.restriccion(vendedor), semanas_con_incidencia=sorted(semanas))

    def _actualizar_restriccion(self, vendedor: str) -> None:
        estado = self.estado_vendedor(vendedor)
        anterior = estado.restriccion
        politica = reglas(self.hoy)
        if politica is None:
            return
        umbral = politica.semanas_consecutivas
        racha, fundamento = [], ()
        for semana in estado.semanas_con_incidencia:
            if racha and semana != racha[-1] + timedelta(days=7):
                racha.clear()
            racha.append(semana)
            if len(racha) >= umbral:
                fundamento = tuple(racha[-umbral:])

        if fundamento:
            nueva = RestriccionCotizaciones(vendedor_id=vendedor, estado="activa", semanas_fundamento=fundamento,
                                            activa_desde=anterior.activa_desde if anterior.estado != "inactiva" else self.hoy)
        elif anterior.estado == "activa":
            nueva = anterior.model_copy(update={"estado": "en_reevaluacion"})
        else:
            return
        if nueva != anterior:
            self.almacen.restricciones_cotizaciones[vendedor] = nueva
            self.almacen.registrar("restriccion_cotizaciones_actualizada", None, nueva.model_dump(mode="json"))

    def levantar_restriccion(self, vendedor: str, comando: LevantarRestriccion) -> EstadoVendedorCotizaciones:
        self._autoridad(comando, vendedor, supervisor=True)
        actual = self.restriccion(vendedor)
        if actual.estado != "en_reevaluacion":
            raise conflicto("restriccion_no_reevaluable", "La restricción necesita una rectificación de su fundamento")
        nueva = RestriccionCotizaciones(vendedor_id=vendedor, levantada_en=self.hoy)
        self.almacen.restricciones_cotizaciones[vendedor] = nueva
        self.almacen.registrar("restriccion_cotizaciones_levantada", None, {
            **nueva.model_dump(mode="json"), "usuario": comando.usuario, "motivo": comando.motivo,
            "semanas_reevaluadas": [str(s) for s in actual.semanas_fundamento],
        })
        return self.estado_vendedor(vendedor)

    @staticmethod
    def _autoridad(comando: ActorCotizaciones, vendedor: str, *, supervisor: bool = False) -> None:
        if supervisor:
            permitido = comando.rol == "supervisor_comercial" and comando.usuario != vendedor
        else:
            permitido = comando.rol == "vendedor" and comando.usuario == vendedor
        if not permitido:
            raise HTTPException(403, ("rol_no_permitido", "El actor no tiene autoridad para esta operación"))

    @staticmethod
    def _version(cotizacion: CotizacionSimulada, version: int | None) -> None:
        if cotizacion.version != version:
            raise conflicto("version_obsoleta", "Trabaje sobre la versión vigente de la cotización")

    @staticmethod
    def _borrador(cotizacion: CotizacionSimulada) -> None:
        if cotizacion.hechos:
            raise conflicto("etapa_invalida", "La operación requiere una cotización en preparación")

    @staticmethod
    def _autorizacion_previa(cotizacion: CotizacionSimulada, fecha: date) -> bool | None:
        previa = cotizacion.autorizacion_previa_fecha
        revision = cotizacion.revision
        if (previa is not None and previa <= fecha) or (
                revision.estado == "autorizada" and revision.fecha is not None and revision.fecha <= fecha):
            return True
        return False if cotizacion.autorizacion_observada == "ausente" else None

    def _evaluar(self, cotizacion: CotizacionSimulada) -> EvaluacionCotizacion:
        if not cotizacion.hechos:
            return evaluar_cotizacion(cotizacion.datos, self.hoy, cotizacion.revision.estado == "autorizada")

        fecha = min(cotizacion.hechos.values())
        autorizada = self._autorizacion_previa(cotizacion, fecha)
        return evaluar_cotizacion(cotizacion.datos_verificados or cotizacion.datos, fecha, autorizada, observada=True)

    def detalle(self, cotizacion: CotizacionSimulada) -> DetalleCotizacionSimulada:
        return DetalleCotizacionSimulada(cotizacion=cotizacion, evaluacion=self._evaluar(cotizacion),
                                         restriccion=self.restriccion(cotizacion.vendedor_id))

    def _incidencia(self, cotizacion: CotizacionSimulada, fecha: date, etapa: EtapaComercial,
                    evaluacion: EvaluacionCotizacion) -> None:
        existente = next((i for i in cotizacion.incidencias if i.version == cotizacion.version), None)
        if existente is not None and existente.vigente and existente.fecha_hecho <= fecha:
            return
        nueva = IncidenciaCotizacion(version=cotizacion.version, fecha_hecho=fecha, etapa=etapa,
                                     motivo=evaluacion.motivo, datos=cotizacion.datos_verificados or cotizacion.datos,
                                     politica=evaluacion.politica)
        if existente is not None:
            cotizacion.incidencias.remove(existente)
        cotizacion.incidencias.append(nueva)
        self.almacen.registrar("incidencia_cotizacion_confirmada", None, {
            "cotizacion_id": cotizacion.cotizacion_id, **nueva.model_dump(mode="json"),
        })

    def _preparar(self, ident: str, cmd: PrepararCotizacion) -> CotizacionSimulada:
        cotizacion = self.almacen.cotizaciones.get(ident)
        self._autoridad(cmd, cotizacion.vendedor_id if cotizacion else cmd.usuario)
        if cotizacion is None:
            if cmd.version is not None:
                raise conflicto("version_invalida", "La creación de la cotización comienza en la versión 1")
            return CotizacionSimulada(cotizacion_id=ident, vendedor_id=cmd.usuario, datos=cmd.datos)

        self._borrador(cotizacion)
        if cotizacion.version == 1 and cmd.version is None and cotizacion.datos == cmd.datos:
            return cotizacion
        self._version(cotizacion, cmd.version)
        if cotizacion.datos != cmd.datos:
            cotizacion.version += 1
            cotizacion.datos = cmd.datos
            cotizacion.revision = RevisionCotizacion()
        return cotizacion

    def _resolver_revision(self, cotizacion: CotizacionSimulada, cmd: ResolverRevision) -> None:
        self._borrador(cotizacion)
        if cotizacion.revision.estado != "pendiente":
            raise conflicto("revision_no_pendiente", "El vendedor debe solicitar revisión primero")
        if cmd.decision == "autorizar":
            evaluacion = evaluar_cotizacion(cotizacion.datos, self.hoy, True)
            if evaluacion.resultado != "cumple":
                raise conflicto("autorizacion_no_permitida", evaluacion.motivo)
        estado = {"autorizar": "autorizada", "pedir_ajuste": "devuelta", "rechazar": "rechazada"}[cmd.decision]
        cotizacion.revision = RevisionCotizacion(estado=estado, fecha=self.hoy, supervisor=cmd.usuario, motivo=cmd.motivo)

    def _emitir(self, cotizacion: CotizacionSimulada) -> str | None:
        if cotizacion.emision_controlada:
            return None
        self._borrador(cotizacion)
        evaluacion = self._evaluar(cotizacion)
        if evaluacion.resultado in INCUMPLIMIENTOS:
            self._incidencia(cotizacion, self.hoy, "en_preparacion", evaluacion)
            return evaluacion.motivo
        if evaluacion.resultado == "indeterminada":
            return evaluacion.motivo
        revision = cotizacion.revision.estado
        if revision != "autorizada" and (self.restriccion(cotizacion.vendedor_id).estado != "inactiva"
                                        or revision != "sin_solicitud"):
            return "La cotización requiere revisión o ajuste antes de emitir"
        cotizacion.hechos["enviada"] = self.hoy
        cotizacion.estado_comercial = "enviada"
        cotizacion.emision_controlada = True
        return None

    def _registrar_etapa(self, ident: str, cmd: RegistrarEtapa) -> CotizacionSimulada:
        cotizacion = self.almacen.cotizaciones.get(ident)
        self._autoridad(cmd, cotizacion.vendedor_id if cotizacion else cmd.usuario)
        if cmd.fecha_hecho > self.hoy:
            raise conflicto("hecho_futuro", "La fecha del hecho supera el reloj de la simulación")
        if cotizacion is None:
            if cmd.version not in (None, 1):
                raise conflicto("version_invalida", "El primer registro comercial comienza en la versión 1")
            cotizacion = CotizacionSimulada(cotizacion_id=ident, vendedor_id=cmd.usuario,
                                           datos=cmd.datos or DatosCotizacion())
        else:
            self._version(cotizacion, cmd.version)
            if cmd.datos is not None and cotizacion.datos != cmd.datos:
                if cotizacion.hechos:
                    raise conflicto("datos_en_conflicto", "El Supervisor debe rectificar los datos ya registrados")
                cotizacion.version += 1
                cotizacion.datos = cmd.datos
                cotizacion.revision = RevisionCotizacion()

        actual = cotizacion.hechos.get(cmd.etapa)
        if actual is not None and actual != cmd.fecha_hecho:
            raise conflicto("fecha_en_conflicto", "La etapa ya está registrada en otra fecha")
        hechos = {**cotizacion.hechos, cmd.etapa: cmd.fecha_hecho}
        fechas = [hechos[etapa] for etapa in ETAPAS if etapa in hechos]
        if fechas != sorted(fechas):
            raise conflicto("orden_de_etapas", "Las fechas de envío, aceptación y venta deben seguir ese orden")

        cambia_autorizacion = cmd.autorizacion_previa not in (None, cotizacion.autorizacion_observada)
        if cambia_autorizacion:
            if cotizacion.autorizacion_observada != "desconocida" or cotizacion.autorizacion_previa_fecha is not None:
                raise conflicto("autorizacion_en_conflicto", "El Supervisor debe verificar la autorización previa")
            cotizacion.autorizacion_observada = cmd.autorizacion_previa
        if actual is None or cambia_autorizacion:
            cotizacion.hechos = hechos
            cotizacion.estado_comercial = next(etapa for etapa in reversed(ETAPAS) if etapa in hechos)
            self._evaluar_compromiso(cotizacion)
        return cotizacion

    def _evaluar_compromiso(self, cotizacion: CotizacionSimulada, *, rectificacion: bool = False) -> None:
        primera_etapa = next(etapa for etapa in ETAPAS if etapa in cotizacion.hechos)
        fecha = cotizacion.hechos[primera_etapa]
        evaluacion = self._evaluar(cotizacion)
        if evaluacion.resultado in INCUMPLIMIENTOS:
            self._incidencia(cotizacion, fecha, primera_etapa, evaluacion)
        if rectificacion and evaluacion.resultado != "indeterminada":
            for incidencia in cotizacion.incidencias:
                if incidencia.version == cotizacion.version and incidencia.etapa != "en_preparacion":
                    incidencia.vigente = evaluacion.resultado in INCUMPLIMIENTOS
                    incidencia.datos = cotizacion.datos_verificados or cotizacion.datos
                    incidencia.motivo = evaluacion.motivo
                    incidencia.politica = evaluacion.politica

        activa_desde = self.restriccion(cotizacion.vendedor_id).activa_desde
        sin_revision_previa = (not cotizacion.emision_controlada and activa_desde is not None and fecha >= activa_desde
                               and self._autorizacion_previa(cotizacion, fecha) is not True)
        motivo = None
        if evaluacion.resultado != "cumple":
            motivo = evaluacion.motivo
        elif sin_revision_previa:
            motivo = "Falta constancia de revisión previa durante la restricción del vendedor"
        elif rectificacion and cotizacion.tratamiento is not None:
            motivo = "La evidencia rectificada requiere revisar el tratamiento anterior"
        cotizacion.revision_compromiso_pendiente = motivo is not None
        cotizacion.motivo_revision_compromiso = motivo

    def _rectificar(self, cotizacion: CotizacionSimulada, cmd: RectificarCotizacion) -> None:
        if cmd.datos_verificados is None and cmd.autorizacion_previa is None and cmd.autorizacion_previa_fecha is None:
            raise conflicto("rectificacion_vacia", "Indique los datos o la autorización que la evidencia rectifica")
        if cmd.autorizacion_previa is not None and cmd.autorizacion_previa_fecha is not None:
            raise conflicto("prueba_contradictoria", "Indique la fecha de autorización o su ausencia")
        if cmd.sobre == "intento_de_emision":
            incidencia = next((i for i in cotizacion.incidencias
                               if i.version == cmd.version and i.etapa == "en_preparacion"), None)
            if incidencia is None:
                raise conflicto("intento_no_encontrado", "Esa versión no tiene una incidencia de preparación")
            self._fecha_autorizacion(cmd.autorizacion_previa_fecha, incidencia.fecha_hecho)
            datos = cmd.datos_verificados or incidencia.datos
            autorizada = None if cmd.autorizacion_previa == "desconocida" else cmd.autorizacion_previa_fecha is not None
            evaluacion = evaluar_cotizacion(datos, incidencia.fecha_hecho, autorizada)
            if evaluacion.resultado != "indeterminada":
                incidencia.vigente = evaluacion.resultado in INCUMPLIMIENTOS
                incidencia.datos = datos
                incidencia.motivo = evaluacion.motivo
                incidencia.politica = evaluacion.politica
            return

        self._version(cotizacion, cmd.version)
        if not cotizacion.hechos:
            raise conflicto("hecho_no_encontrado", "La cotización todavía no tiene un hecho comercial registrado")
        self._fecha_autorizacion(cmd.autorizacion_previa_fecha, min(cotizacion.hechos.values()))
        if cmd.datos_verificados is not None:
            cotizacion.datos_verificados = cmd.datos_verificados
        if cmd.autorizacion_previa is not None:
            cotizacion.autorizacion_observada = cmd.autorizacion_previa
            cotizacion.autorizacion_previa_fecha = None
        if cmd.autorizacion_previa_fecha is not None:
            cotizacion.autorizacion_previa_fecha = cmd.autorizacion_previa_fecha
            cotizacion.autorizacion_observada = "desconocida"
        self._evaluar_compromiso(cotizacion, rectificacion=True)

    @staticmethod
    def _fecha_autorizacion(autorizacion: date | None, hecho: date) -> None:
        if autorizacion is not None and autorizacion > hecho:
            raise conflicto("autorizacion_posterior", "La autorización posterior no modifica el hecho registrado")

    @staticmethod
    def _resolver_compromiso(cotizacion: CotizacionSimulada, cmd: ResolverCompromiso) -> None:
        if not cotizacion.revision_compromiso_pendiente:
            raise conflicto("compromiso_no_pendiente", "El compromiso no tiene una revisión pendiente")
        cotizacion.tratamiento = TratamientoCompromiso(
            etapa=cotizacion.estado_comercial, decision=cmd.decision, supervisor=cmd.usuario, motivo=cmd.motivo)
        cotizacion.revision_compromiso_pendiente = False

    def aplicar(self, ident: str, cmd: ComandoCotizacion) -> ResultadoCotizacionSimulada:
        anterior = self.almacen.cotizaciones.get(ident)
        anterior = anterior.model_copy(deep=True) if anterior is not None else None
        resultado, motivo = "registrado", None
        if isinstance(cmd, PrepararCotizacion):
            cotizacion = self._preparar(ident, cmd)
        elif isinstance(cmd, RegistrarEtapa):
            cotizacion = self._registrar_etapa(ident, cmd)
        else:
            cotizacion = self.obtener(ident)
            self._autoridad(cmd, cotizacion.vendedor_id,
                            supervisor=isinstance(cmd, (ResolverRevision, RectificarCotizacion, ResolverCompromiso)))
            if isinstance(cmd, RectificarCotizacion):
                self._rectificar(cotizacion, cmd)
            else:
                self._version(cotizacion, cmd.version)
                if isinstance(cmd, ResolverRevision):
                    self._resolver_revision(cotizacion, cmd)
                elif isinstance(cmd, ResolverCompromiso):
                    self._resolver_compromiso(cotizacion, cmd)
                elif cmd.accion == "solicitar_revision":
                    self._borrador(cotizacion)
                    if cotizacion.revision.estado == "sin_solicitud":
                        cotizacion.revision = RevisionCotizacion(estado="pendiente")
                    elif cotizacion.revision.estado != "pendiente":
                        raise conflicto("revision_resuelta", "Prepare una versión nueva para volver a revisarla")
                else:
                    motivo = self._emitir(cotizacion)
                    resultado = "emision_bloqueada" if motivo else "emitida"

        self.almacen.cotizaciones[ident] = cotizacion
        if cotizacion != anterior or resultado == "emision_bloqueada" or isinstance(cmd, RectificarCotizacion):
            self.almacen.registrar("cotizacion_simulada", None, {
                "cotizacion_id": ident, "version": cotizacion.version, "estado": cotizacion.estado_comercial,
                "fecha_simulada": str(self.hoy), "comando": cmd.model_dump(mode="json"),
                "resultado": resultado, "motivo": motivo,
            })
            self._actualizar_restriccion(cotizacion.vendedor_id)
        detalle = self.detalle(cotizacion)
        return ResultadoCotizacionSimulada(cotizacion=detalle.cotizacion, evaluacion=detalle.evaluacion,
                                            restriccion=detalle.restriccion, resultado=resultado, motivo=motivo)


def crear_router(almacen: Almacen) -> APIRouter:
    router = APIRouter(prefix="/simulacion/cotizaciones", tags=["Simulación de cotizaciones"], responses=ERRORES)
    simulacion = SimulacionCotizaciones(almacen)

    @router.get("/vendedores/{vendedor_id}")
    def estado_vendedor(vendedor_id: Identificador) -> EstadoVendedorCotizaciones:
        with almacen.transaccion():
            return simulacion.estado_vendedor(vendedor_id).model_copy(deep=True)

    @router.post("/vendedores/{vendedor_id}/levantar-restriccion")
    def levantar_restriccion(vendedor_id: Identificador, comando: LevantarRestriccion) -> EstadoVendedorCotizaciones:
        with almacen.transaccion():
            return simulacion.levantar_restriccion(vendedor_id, comando).model_copy(deep=True)

    @router.get("/{cotizacion_id}")
    def detalle_cotizacion(cotizacion_id: Identificador) -> DetalleCotizacionSimulada:
        with almacen.transaccion():
            return simulacion.detalle(simulacion.obtener(cotizacion_id)).model_copy(deep=True)

    @router.post("/{cotizacion_id}/eventos")
    def registrar_evento(cotizacion_id: Identificador,
                         comando: Annotated[ComandoCotizacion, Body(discriminator="accion")]) -> ResultadoCotizacionSimulada:
        with almacen.transaccion():
            return simulacion.aplicar(cotizacion_id, comando).model_copy(deep=True)

    return router
