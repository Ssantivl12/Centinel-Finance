"""Orquesta el diagnóstico sintético y sus tareas internas."""

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException

from conocimiento.catalogo import PoliticaInvalida
from contratos.api import Error
from contratos.churn_simulado import (
    AplicarPlanChurn, CasoChurnSimulado, ComandoChurn, ConstanciaCarteraChurn, ConstanciaComprasChurn,
    ContactoChurnSimulado, DecidirPlanChurn, DecidirSeguimientoChurn, DecisionChurnSimulada, DiagnosticoChurnSimulado, EscenarioChurn,
    EvidenciaChurn, IncorporarHechoChurn, InvestigarChurn, PlanChurnSimulado, RecompraChurnSimulada,
    RegistrarContactoChurn, SeguimientoComercialChurn, TareaChurnSimulada, VarianteChurn,
)
from datos.churn_simulado import (
    FECHA_PAGO, RECEPCION, REGISTRO_PAGO, detectar_ausencia, evaluar_contexto, evidencia_inicial,
)
from plataforma.almacen import Almacen

ERRORES = {codigo: {"model": Error} for codigo in (403, 404, 409, 422, 503)}


class SimulacionChurn:
    def __init__(self, almacen: Almacen):
        self.almacen = almacen

    @property
    def hoy(self) -> date:
        return self.almacen.fecha_simulada

    def obtener(self, escenario: EscenarioChurn) -> CasoChurnSimulado:
        caso = self.almacen.casos_churn_simulado.get(escenario)
        if caso is None:
            raise HTTPException(404, ("caso_no_abierto", "Abra el escenario antes de registrar eventos"))
        return caso

    def abrir(self, escenario: EscenarioChurn, variante: VarianteChurn) -> CasoChurnSimulado:
        if variante != "normal" and (escenario, variante) not in (("B", "otra_bodega"), ("C", "cartera_no_disponible")):
            raise HTTPException(422, ("variante_invalida", "La variante no corresponde al escenario"))
        if anterior := self.almacen.casos_churn_simulado.get(escenario):
            if anterior.variante != variante:
                raise HTTPException(409, ("variante_ya_elegida", "El caso ya está abierto con otra variante"))
            return anterior
        senal = detectar_ausencia(escenario, self.hoy)
        if senal is None:
            raise HTTPException(409, ("sin_senal_de_ausencia", "La ausencia todavía no supera tres intervalos"))
        caso = CasoChurnSimulado(
            id=f"CHURN-SIM-{escenario}", escenario=escenario, variante=variante,
            cliente_id=f"CLIENTE-SIM-{escenario}", sku_habitual="SKU-SIM-1", bodega_id="BODEGA-SIM-1", senal=senal,
        )
        self.almacen.casos_churn_simulado[escenario] = caso
        self.almacen.registrar("churn_simulado_abierto", caso.id, senal.model_dump(mode="json"))
        return caso

    def _diagnostico(self, caso: CasoChurnSimulado) -> DiagnosticoChurnSimulado:
        try:
            return evaluar_contexto(caso, self.hoy)
        except (FileNotFoundError, PoliticaInvalida, KeyError) as error:
            raise HTTPException(503, ("politica_no_disponible", "No se pudo consultar el tramo de cartera vigente")) from error

    def _registrar_evidencia(self, caso: CasoChurnSimulado, evidencia: EvidenciaChurn) -> None:
        caso.evidencia.append(evidencia)
        self.almacen.registrar("churn_simulado_evidencia", caso.id, evidencia.model_dump(mode="json"))

    def _revisar(self, caso: CasoChurnSimulado) -> None:
        actual = caso.planes[-1] if caso.planes else None
        nuevo = self._diagnostico(caso)
        # El paso de un día, por sí solo, no cambia qué condiciones debe respetar el plan.
        if actual and self._mismo_contexto(actual.diagnostico, nuevo) and (
            not actual.decision or actual.decision.resultado == "aceptar"
        ):
            return
        if actual and actual.vigente:
            actual.vigente = False
            if actual.tarea and actual.tarea.estado in ("pendiente", "suspendida"):
                actual.tarea.estado = "en_revision"
            self.almacen.registrar("churn_simulado_revision_requerida", caso.id, {"version": actual.version})
        if caso.recompra is None and not self._seguimiento_cerrado(caso):
            plan = PlanChurnSimulado(version=len(caso.planes) + 1, diagnostico=nuevo)
            caso.planes.append(plan)
            self.almacen.registrar("churn_simulado_propuesta", caso.id, plan.model_dump(mode="json"))

    @staticmethod
    def _mismo_contexto(anterior: DiagnosticoChurnSimulado, nuevo: DiagnosticoChurnSimulado) -> bool:
        variables_de_tiempo = {"corte", "dias_vencidos"}
        return anterior.model_dump(exclude=variables_de_tiempo) == nuevo.model_dump(exclude=variables_de_tiempo)

    def _plan(self, caso: CasoChurnSimulado, version: int) -> PlanChurnSimulado:
        if version > len(caso.planes):
            raise HTTPException(409, ("plan_no_encontrado", "Investigue el caso y seleccione una versión del plan"))
        return caso.planes[version - 1]

    def _vigente(self, caso: CasoChurnSimulado, plan: PlanChurnSimulado) -> None:
        if caso.recompra:
            raise HTTPException(409, ("episodio_cerrado", "La recompra ya cerró el episodio de ausencia"))
        if not plan.vigente or not self._mismo_contexto(plan.diagnostico, self._diagnostico(caso)):
            raise HTTPException(409, ("revision_requerida", "Investigue el contexto vigente antes de continuar"))

    @staticmethod
    def _seguimiento_cerrado(caso: CasoChurnSimulado) -> bool:
        return caso.seguimiento_comercial is not None and caso.seguimiento_comercial.estado == "cerrado_sin_intervencion"

    @staticmethod
    def _intervencion_habilitada(caso: CasoChurnSimulado) -> None:
        if caso.seguimiento_comercial and caso.seguimiento_comercial.estado != "activo":
            raise HTTPException(409, ("intervencion_suspendida", "Comercial dejó el caso en observación o cerró su seguimiento"))

    def _aplicar(self, caso: CasoChurnSimulado, plan: PlanChurnSimulado) -> None:
        if plan.tarea is not None:
            return
        self._intervencion_habilitada(caso)
        self._vigente(caso, plan)
        if plan.decision is None or plan.decision.resultado != "aceptar":
            raise HTTPException(409, ("plan_no_aprobado", "Comercial debe aceptar esta versión antes de crear la tarea"))
        intervencion = plan.diagnostico.intervencion
        plan.tarea = TareaChurnSimulada(
            id=f"{caso.id}:v{plan.version}:{intervencion}", intervencion=intervencion,
            instruccion=plan.diagnostico.instruccion, fecha_creacion=self.hoy,
            fecha_revision=self.hoy + timedelta(days=7),
        )
        self.almacen.registrar("churn_simulado_tarea_creada", caso.id, {
            "version": plan.version, "tarea": plan.tarea.model_dump(mode="json"),
        })

    def _decidir(self, caso: CasoChurnSimulado, plan: PlanChurnSimulado, evento: DecidirPlanChurn) -> None:
        self._intervencion_habilitada(caso)
        self._vigente(caso, plan)
        if plan.decision:
            if (plan.decision.resultado, plan.decision.usuario, plan.decision.motivo) == (
                evento.decision, evento.usuario, evento.motivo
            ):
                return
            raise HTTPException(409, ("decision_registrada", "La versión ya tiene una decisión"))
        plan.decision = DecisionChurnSimulada(
            resultado=evento.decision, usuario=evento.usuario, motivo=evento.motivo, fecha=self.hoy,
        )
        self.almacen.registrar("churn_simulado_decision", caso.id, {
            "version": plan.version, "rol": evento.rol, **plan.decision.model_dump(mode="json"),
        })

    def _seguir(self, caso: CasoChurnSimulado, plan: PlanChurnSimulado, evento: DecidirSeguimientoChurn) -> None:
        estado = {"observar": "en_observacion", "cerrar_sin_intervencion": "cerrado_sin_intervencion", "retomar": "activo"}[evento.decision]
        actual = caso.seguimiento_comercial
        if actual and (actual.estado, actual.version, actual.usuario, actual.motivo) == (
            estado, plan.version, evento.usuario, evento.motivo
        ):
            return
        if self._seguimiento_cerrado(caso):
            raise HTTPException(409, ("seguimiento_cerrado", "El seguimiento comercial ya tiene una decisión de cierre"))
        if plan.version != caso.planes[-1].version:
            raise HTTPException(409, ("version_obsoleta", "Seleccione la versión actual del diagnóstico"))
        if evento.decision != "cerrar_sin_intervencion":
            self._vigente(caso, plan)
        if evento.decision == "retomar" and (actual is None or actual.estado != "en_observacion"):
            raise HTTPException(409, ("observacion_no_activa", "Solo se puede retomar un seguimiento en observación"))

        revisar = self.hoy + timedelta(days=7) if evento.decision == "observar" else None
        seguimiento = SeguimientoComercialChurn(
            estado=estado, version=plan.version, usuario=evento.usuario,
            motivo=evento.motivo, fecha=self.hoy, revisar_en=revisar,
        )
        caso.seguimiento_comercial = seguimiento
        if plan.tarea and plan.tarea.estado in ("pendiente", "suspendida"):
            plan.tarea.estado = {"observar": "suspendida", "cerrar_sin_intervencion": "cancelada", "retomar": "pendiente"}[evento.decision]
        self.almacen.registrar("churn_simulado_seguimiento_comercial", caso.id, seguimiento.model_dump(mode="json"))

    def _contacto(self, caso: CasoChurnSimulado, plan: PlanChurnSimulado, evento: RegistrarContactoChurn) -> None:
        tarea = plan.tarea
        if not tarea:
            raise HTTPException(409, ("tarea_pendiente_de_creacion", "Aplique el plan antes de registrar el contacto"))
        if contacto := tarea.contacto:
            if (contacto.usuario, contacto.resultado, contacto.nota) == (evento.usuario, evento.resultado, evento.nota):
                return
            raise HTTPException(409, ("contacto_registrado", "La tarea ya tiene un contacto registrado"))
        self._intervencion_habilitada(caso)
        if not plan.vigente or not self._mismo_contexto(plan.diagnostico, self._diagnostico(caso)):
            raise HTTPException(409, ("revision_requerida", "Revise la tarea ante el cambio de evidencia"))
        tarea.contacto = ContactoChurnSimulado(
            resultado=evento.resultado, usuario=evento.usuario, nota=evento.nota, fecha=self.hoy,
        )
        tarea.estado = "contacto_registrado"
        self.almacen.registrar("churn_simulado_contacto", caso.id, {
            "version": plan.version, "tarea_id": tarea.id, "rol": evento.rol, **tarea.contacto.model_dump(mode="json"),
        })

    def _incorporar(self, caso: CasoChurnSimulado, evento: IncorporarHechoChurn) -> None:
        if evento.hecho == "recompra":
            if caso.recompra:
                return
            if self.hoy <= caso.senal.corte:
                raise HTTPException(409, ("hecho_futuro", "Avance el reloj para observar una recompra posterior al corte"))
            caso.recompra = RecompraChurnSimulada(
                referencia=f"RECOMPRA-SIM-{caso.escenario}", fecha_efectiva=self.hoy, fecha_registro=self.hoy,
            )
            caso.estado_episodio = "recompra_observada"
            self.almacen.registrar("churn_simulado_recompra", caso.id, caso.recompra.model_dump(mode="json"))
            return
        if not caso.evidencia:
            raise HTTPException(409, ("diagnostico_pendiente", "Investigue el caso antes de incorporar hechos"))

        if evento.hecho == "pago_tardio" and caso.escenario == "A":
            desde = REGISTRO_PAGO
            evidencia = ConstanciaCarteraChurn(
                referencia="PAGO-SIM-A", fecha_efectiva=FECHA_PAGO, fecha_registro=self.hoy,
                estado="pago_confirmado", factura_id="FACTURA-SIM-A", saldo_vencido_cop=0,
            )
        elif evento.hecho == "recepcion_confirmada" and caso.escenario == "B":
            desde = RECEPCION
            evidencia = ConstanciaComprasChurn(
                referencia="RECEPCION-SIM-B", fecha_efectiva=desde, fecha_registro=self.hoy,
                estado="recepcion_confirmada", sku=caso.sku_habitual, unidades_disponibles=10,
                bodega_id="BODEGA-SIM-2" if caso.variante == "otra_bodega" else caso.bodega_id,
            )
        elif evento.hecho == "cartera_disponible" and caso.variante == "cartera_no_disponible":
            desde = self.hoy
            evidencia = ConstanciaCarteraChurn(
                referencia="CARTERA-SIM-C-RECUPERADA", fecha_efectiva=self.hoy, fecha_registro=self.hoy,
                estado="sin_saldo_vencido", saldo_vencido_cop=0,
            )
        else:
            raise HTTPException(422, ("hecho_invalido", "El hecho no corresponde al escenario"))
        if self.hoy < desde:
            raise HTTPException(409, ("hecho_futuro", f"El hecho se puede incorporar desde {desde}"))
        if any(e.referencia == evidencia.referencia for e in caso.evidencia):
            return
        self._registrar_evidencia(caso, evidencia)
        self._revisar(caso)

    def procesar(self, caso: CasoChurnSimulado, evento: ComandoChurn) -> None:
        if isinstance(evento, InvestigarChurn):
            if self._seguimiento_cerrado(caso):
                raise HTTPException(409, ("seguimiento_cerrado", "El seguimiento comercial ya está cerrado"))
            if caso.recompra:
                raise HTTPException(409, ("episodio_cerrado", "La recompra ya cerró el episodio de ausencia"))
            if not caso.evidencia:
                for evidencia in evidencia_inicial(caso, self.hoy):
                    self._registrar_evidencia(caso, evidencia)
            self._revisar(caso)
        elif isinstance(evento, IncorporarHechoChurn):
            self._incorporar(caso, evento)
        elif isinstance(evento, AplicarPlanChurn):
            self._aplicar(caso, self._plan(caso, evento.version))
        else:
            if evento.rol != "comercial":
                raise HTTPException(403, ("rol_no_permitido", "El rol Comercial decide y registra el contacto"))
            plan = self._plan(caso, evento.version)
            if isinstance(evento, DecidirPlanChurn):
                self._decidir(caso, plan, evento)
            elif isinstance(evento, DecidirSeguimientoChurn):
                self._seguir(caso, plan, evento)
            else:
                self._contacto(caso, plan, evento)


def crear_router(almacen: Almacen) -> APIRouter:
    router = APIRouter(prefix="/simulacion/churn", tags=["Simulación de churn"], responses=ERRORES)
    simulacion = SimulacionChurn(almacen)

    @router.post("/{escenario}/abrir", response_model=CasoChurnSimulado)
    def abrir_churn_simulado(escenario: EscenarioChurn, variante: VarianteChurn = "normal") -> CasoChurnSimulado:
        with almacen.transaccion():
            return simulacion.abrir(escenario, variante).model_copy(deep=True)

    @router.get("/{escenario}", response_model=CasoChurnSimulado)
    def detalle_churn_simulado(escenario: EscenarioChurn) -> CasoChurnSimulado:
        with almacen.transaccion():
            return simulacion.obtener(escenario).model_copy(deep=True)

    @router.post("/{escenario}/eventos", response_model=CasoChurnSimulado)
    def evento_churn_simulado(
        escenario: EscenarioChurn, evento: Annotated[ComandoChurn, Body(discriminator="accion")],
    ) -> CasoChurnSimulado:
        with almacen.transaccion():
            caso = simulacion.obtener(escenario)
            simulacion.procesar(caso, evento)
            return caso.model_copy(deep=True)

    return router
