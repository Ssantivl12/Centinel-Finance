"""Orquestador: dispara y reanuda el grafo de cada alerta y convierte cada falla en un estado del contrato."""

import logging
import os
import uuid
from collections.abc import Callable
from typing import Any

import psycopg
from langgraph.types import Command

from agentes import ejecutor
from agentes.vigencia import validar_contexto
from agentes.consultas import conectar
from agentes.errores import FalloAgente
from agentes.escenarios import ESCENARIOS, Escenario
from agentes.grafo import Dependencias, crear_grafo
from agentes.modelos import cliente_modelo, ClienteModelo
from agentes.jev import ClienteJev
from agentes.investigacion import EvidenciaCliente
from datos.clientes import fuente_configurada
from contratos.alerta import Alerta, EstadoAlerta
from contratos.consulta import ConsultaRegistrada
from contratos.paquete import DecisionHumana, TipoDecision
from plataforma.almacen import Almacen

log = logging.getLogger("centinela.orquestador")
Evidencia = Callable[[Alerta, Escenario], list[ConsultaRegistrada]]


def evidencia_postgres(url: str) -> Evidencia:
    def evidencia(alerta: Alerta, escenario: Escenario) -> list[ConsultaRegistrada]:
        try:
            with conectar(url) as conexion:
                return escenario.consultas(conexion, alerta)
        except psycopg.Error as error:
            raise FalloAgente("datos_no_disponibles",
                              f"No se pudo consultar la base de datos ({error.__class__.__name__})") from error
    return evidencia


class Orquestador:
    def __init__(self, cliente_ia: ClienteModelo, almacen: Almacen, evidencia: Evidencia, jev=None, checkpointer=None) -> None:
        self._almacen = almacen
        self._evidencia = evidencia
        self._grafo = crear_grafo(Dependencias(cliente_ia=cliente_ia, almacen=almacen, evidencia=evidencia,
                                             jev=jev, checkpointer=checkpointer))

    @property
    def _hilos(self):
        return self._almacen.hilos

    def soporta(self, alerta: Alerta) -> bool:
        return alerta.tipo in ESCENARIOS

    def analizar(self, alert_id: str) -> None:
        hilo = f"{alert_id}-{uuid.uuid4().hex[:8]}"
        with self._almacen.transaccion():
            self._hilos[alert_id] = hilo
        self._correr(alert_id, {"alert_id": alert_id, "hilo": hilo})

    def en_pausa(self, alert_id: str) -> bool:
        hilo = self._hilos.get(alert_id)
        return hilo is not None and self._grafo.get_state(self._config(hilo)).next == ("aprobacion",)

    def validar_decision(self, alert_id: str, decision: DecisionHumana) -> None:
        if decision.decision == TipoDecision.rechazar:
            return
        paquete = self._almacen.paquetes[alert_id]
        alternativa = next((a for a in paquete.alternativas if a.accion_id == decision.accion_id), None)
        if alternativa is not None:
            ejecutor.validar(alternativa, decision.parametros or alternativa.parametros)
            if alternativa.roles_permitidos and decision.rol not in alternativa.roles_permitidos:
                raise ejecutor.AccionNoPermitida('El rol no está habilitado para esta acción')
        alerta=self._almacen.alertas[alert_id]
        validar_contexto(alerta, paquete, decision, self._almacen.fecha_simulada, self._evidencia)

    def reanudar(self, alert_id: str, decision: DecisionHumana) -> None:
        self._correr(alert_id, Command(resume=decision.model_dump(mode="json")))

    def reiniciar(self) -> None:
        self._hilos.clear()

    @staticmethod
    def _config(hilo: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": hilo}}

    def _correr(self, alert_id: str, entrada: Any) -> None:
        hilo=self._hilos[alert_id]
        try:
            self._grafo.invoke(entrada, self._config(hilo))
        except FalloAgente as fallo:
            if self._hilos.get(alert_id)==hilo:
                self._fallar(alert_id, fallo.codigo, fallo.mensaje)
        except Exception as error:
            log.exception("Fallo inesperado del grafo de %s", alert_id)
            if self._hilos.get(alert_id)==hilo:
                self._fallar(alert_id, "error_interno", repr(error))

    def _fallar(self, alert_id: str, codigo: str, mensaje: str) -> None:
        with self._almacen.transaccion():
            self._almacen.registrar("error_agente", alert_id, {"codigo": codigo, "mensaje": mensaje})
            self._almacen.cambiar_estado(alert_id, EstadoAlerta.error, "orquestador")


def crear_orquestador(almacen: Almacen) -> Orquestador | None:
    """Sin proveedor configurado o sin fuente no hay orquestador; la API responde 503 al pedir un análisis."""
    url = os.environ.get("DATABASE_URL")
    fuente=fuente_configurada()
    cliente = cliente_modelo(almacen.registrar_uso_ia) if fuente else None
    if cliente is None:
        return None
    saver=None
    if os.getenv('APP_DATABASE_URL'):
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        pool=ConnectionPool(os.environ['APP_DATABASE_URL'],min_size=1,max_size=3,
            kwargs={'autocommit':True,'prepare_threshold':0,'row_factory':dict_row,'options':'-c search_path=centinela_app'})
        saver=PostgresSaver(pool)
    return Orquestador(cliente, almacen,
        EvidenciaCliente(fuente,evidencia_postgres(url) if url else None),
        jev=ClienteJev(registrar_uso=almacen.registrar_uso_ia),checkpointer=saver)
