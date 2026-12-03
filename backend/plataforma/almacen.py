"""Estado en memoria de la API mientras no exista base de datos de aplicación.

ponytail: todo vive en memoria y se pierde al reiniciar; Plataforma lo reemplaza por Postgres
(alertas, bitácora, memoria, sandbox y checkpointer de LangGraph) en un solo cambio.
"""

import asyncio
import hashlib
import json
import logging
import os
import re
import threading
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import psycopg

from contratos.alerta import Alerta, CambioEstado, EstadoAlerta, Severidad, TipoAlerta, transicion_valida
from contratos.api import EventoBitacora, ResultadoSeguimiento, VerificacionResultado
from contratos.cartera_simulada import CasoCarteraSimulada
from contratos.churn_simulado import CasoChurnSimulado, EscenarioChurn
from contratos.consulta import ConsultaRegistrada
from contratos.cotizaciones import CotizacionSimulada, RestriccionCotizaciones
from contratos.paquete import DecisionHumana, DecisionPackage, RechazoPrevio, TipoDecision
from contratos.quiebre_simulado import CasoQuiebreSimulado
from contratos.retencion_simulada import CasoRetencion
from contratos.seguimiento import Seguimiento
from plataforma.persistencia import RepositorioPostgres, serializable
from vigia.deteccion import Deteccion
from vigia.resultados import HORIZONTES, Revision

log = logging.getLogger(__name__)

Monitor = Callable[[Alerta, date, int], Revision | None]

# CENTINELA_DATOS_EJEMPLO carga otro archivo con el mismo formato (p. ej. herramientas/generar_datos_precios.py).
# Es distinta de CENTINELA_DATOS, que elige la fuente (postgres o csv).
DATOS_EJEMPLO = Path(os.environ.get("CENTINELA_DATOS_EJEMPLO") or Path(__file__).with_name("datos_ejemplo.json"))
FECHA_INICIO = date(2025, 10, 1)
FECHA_FIN = date(2026, 9, 30)
HUELLA_INICIAL = "0" * 64
CERRADAS = frozenset({EstadoAlerta.rechazada, EstadoAlerta.resuelta, EstadoAlerta.sin_resolver,
                      EstadoAlerta.evidencia_insuficiente})
GRAVEDAD = [Severidad.baja, Severidad.media, Severidad.alta, Severidad.critica]


class TransicionInvalida(Exception):
    pass


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _huella(anterior: str, cuerpo: dict[str, Any]) -> str:
    return hashlib.sha256((anterior + json.dumps(cuerpo, sort_keys=True, default=str)).encode()).hexdigest()


class Almacen:
    def __init__(self, app_url: str | None = None, ejemplos: bool = True) -> None:
        # El grafo corre en otro hilo: el candado protege estados y la cadena de huellas.
        self._candado = threading.RLock()
        self._suscriptores: dict[asyncio.Queue, asyncio.AbstractEventLoop] = {}
        self._repositorio = RepositorioPostgres(app_url) if app_url else None
        self._local = threading.local()
        # Estado y versión (actualizado_en) que la memoria comparte con la base tras la última transacción.
        self._sincronizado: dict[str, Any] | None = None
        self._version: datetime | None = None
        self.ejemplos = ejemplos
        self._cargar()
        with self.transaccion():
            pass

    def _cargar(self) -> None:
        crudo = json.loads(DATOS_EJEMPLO.read_text(encoding="utf-8"))
        self.alertas = {a["alert_id"]: Alerta.model_validate(a) for a in crudo["alertas"]}
        self.paquetes = {p["alert_id"]: DecisionPackage.model_validate(p) for p in crudo["paquetes"]}
        self.consultas = {c["query_id"]: ConsultaRegistrada.model_validate(c) for c in crudo["consultas"]}
        self.fecha_simulada = date.fromisoformat(crudo["fecha_corte"])
        self.bitacora: list[EventoBitacora] = []
        # Memoria de decisiones: motivos de rechazo por "tipo:entidad".
        self.memoria: dict[str, list[RechazoPrevio]] = {}
        # Acciones ejecutadas en sandbox, por clave de idempotencia "alerta:accion".
        self.sandbox: dict[str, dict[str, Any]] = {}
        # Seguimiento comercial registrado por usuarios (contactos, observaciones, resultados).
        self.seguimientos: dict[str, list[Seguimiento]] = {}
        # Verificaciones de resultado por alerta: también son las etiquetas de resultado para aprendizaje.
        self.verificaciones: dict[str, list[VerificacionResultado]] = {}
        # Causas (tipo, clave) que se sumaron a otra alerta: cuentan como ya alertadas.
        self.fusionadas: set[tuple[TipoAlerta, str]] = set()
        self.decisiones: list[dict[str, Any]] = []
        self.hilos: dict[str, str] = {}
        self.trabajos: dict[str, dict[str, Any]] = {}
        self.cotizaciones: dict[str, CotizacionSimulada] = {}
        self.restricciones_cotizaciones: dict[str, RestriccionCotizaciones] = {}
        self.casos_churn_simulado: dict[EscenarioChurn, CasoChurnSimulado] = {}
        self.casos_cartera_simulada: dict[str, CasoCarteraSimulada] = {}
        self.casos_quiebre_simulado: dict[str, CasoQuiebreSimulado] = {}
        self.casos_retencion_simulada: dict[str, CasoRetencion] = {}
        if not self.ejemplos:
            self.alertas.clear(); self.paquetes.clear(); self.consultas.clear()
            self.fecha_simulada = FECHA_INICIO

    @property
    def persistente(self):
        return self._repositorio is not None

    def _snapshot(self):
        return serializable({**{k:getattr(self,k) for k in ('alertas','paquetes','consultas','fecha_simulada',
            'bitacora','memoria','sandbox','seguimientos','verificaciones','decisiones','hilos','trabajos',
            'cotizaciones','restricciones_cotizaciones','casos_churn_simulado','casos_cartera_simulada',
            'casos_quiebre_simulado','casos_retencion_simulada')},
            'fusionadas':sorted(self.fusionadas)})

    def _restaurar(self,d):
        for nombre,tipo in [('alertas',Alerta),('paquetes',DecisionPackage),('consultas',ConsultaRegistrada)]:
            setattr(self,nombre,{k:tipo.model_validate(v) for k,v in d[nombre].items()})
        self.fecha_simulada=date.fromisoformat(d['fecha_simulada'])
        self.bitacora=[EventoBitacora.model_validate(x) for x in d['bitacora']]
        self.memoria={k:[RechazoPrevio.model_validate(x) for x in v] for k,v in d['memoria'].items()}
        self.seguimientos={k:[Seguimiento.model_validate(x) for x in v] for k,v in d.get('seguimientos',{}).items()}
        self.verificaciones={k:[VerificacionResultado.model_validate(x) for x in v] for k,v in d.get('verificaciones',{}).items()}
        for nombre, tipo in (('cotizaciones', CotizacionSimulada), ('restricciones_cotizaciones', RestriccionCotizaciones),
                             ('casos_churn_simulado', CasoChurnSimulado), ('casos_cartera_simulada', CasoCarteraSimulada),
                             ('casos_quiebre_simulado', CasoQuiebreSimulado),
                             ('casos_retencion_simulada', CasoRetencion)):
            setattr(self, nombre, {k: tipo.model_validate(v) for k, v in d.get(nombre, {}).items()})
        self.fusionadas={(TipoAlerta(t),c) for t,c in d.get('fusionadas',[])}
        for k,default in [('sandbox',{}),('decisiones',[]),('hilos',{}),('trabajos',{})]: setattr(self,k,d.get(k,default))

    @contextmanager
    def transaccion(self):
        with self._candado:
            if getattr(self._local,'activa',False):
                yield
                return
            self._local.activa=True
            anterior=self._snapshot()
            try:
                if not self._repositorio:
                    yield
                    return
                # Si la memoria sigue igual a lo último leído o escrito, la base solo envía el estado si otro
                # proceso lo cambió desde entonces.
                conocida=self._version if anterior==self._sincronizado else None
                with self._repositorio.unidad(conocida) as (c,d,version):
                    self._local.conexion=c
                    if d is not None: self._restaurar(d)
                    leido=self._snapshot() if d is not None else anterior if version is not None else None
                    yield
                    actual=self._snapshot()
                    if actual!=leido:  # una consulta de solo lectura no reescribe el estado
                        version=self._repositorio.guardar(c,actual,self.bitacora)
                self._sincronizado,self._version=actual,version
            except BaseException:
                self._restaurar(anterior)
                raise
            finally:
                self._local.activa=False
                self._local.conexion=None

    def encolar(self,tipo,alert_id,datos=None):
        existente=next((t for t in self.trabajos.values() if t['tipo']==tipo and t['alert_id']==alert_id
                        and (tipo != 'informar' or t['datos'] == (datos or {}))
                        and t['estado'] in ('pendiente','ejecutando')),None)
        if existente:
            return existente['id']
        clave=f"{tipo}:{alert_id}:{uuid.uuid4().hex}"
        self.trabajos.setdefault(clave,{'id':clave,'tipo':tipo,'alert_id':alert_id,'datos':datos or {},
            'estado':'pendiente','intentos':0,'lease_hasta':None})
        return clave

    # --- reloj
    def avanzar(self, dias: int, vigia: Callable[[date], list[Deteccion]] | None = None,
                monitor: Monitor | None = None) -> tuple[date, list[Alerta]]:
        """Atómico: si el Vigía o el monitor fallan, nada cambia. Con varios días se detecta una vez, en el día final;
        las verificaciones de resultado se hacen en la fecha exacta de cada horizonte cruzado."""
        with self._candado:
            nueva = min(self.fecha_simulada + timedelta(days=dias), FECHA_FIN)
            movio = nueva != self.fecha_simulada
            revisiones = self._revisar_resultados(nueva, monitor) if monitor is not None and movio else []
            detecciones = vigia(nueva) if vigia is not None and movio else []
            self.fecha_simulada = nueva
            self.registrar("reloj_avanzado", None, {"fecha_simulada": nueva.isoformat()})
            for alert_id, (seguimiento, consultas) in revisiones:
                self._aplicar_seguimiento(alert_id, seguimiento, consultas)
            creadas = [alerta for d in detecciones if (alerta := self._agregar(d)) is not None]
        self._publicar_creadas(creadas)
        return nueva, creadas

    def detectar(self, vigia: Callable[[date], list[Deteccion]] | None) -> list[Alerta]:
        """Repite la detección del Vigía al día actual sin mover la fecha: recoge lo que la fuente agregó ese día."""
        with self._candado:
            detecciones = vigia(self.fecha_simulada) if vigia is not None else []
            creadas = [alerta for d in detecciones if (alerta := self._agregar(d)) is not None]
        self._publicar_creadas(creadas)
        return creadas

    def _publicar_creadas(self, creadas: list[Alerta]) -> None:
        for alerta in creadas:
            self.publicar("alerta_creada", {"alert_id": alerta.alert_id, "tipo": alerta.tipo,
                                            "titulo": alerta.titulo, "severidad": alerta.severidad})

    def reiniciar(self, dia: date | None) -> date:
        """Con un día inicial se descartan las alertas de ejemplo posteriores: ese día todavía no existían."""
        with self._candado:
            if any(t['estado']=='ejecutando' for t in self.trabajos.values()):
                raise TransicionInvalida('Espere a que termine el trabajo en curso antes de reiniciar')
            if self.persistente and getattr(self._local,'conexion',None):
                from psycopg.types.json import Jsonb
                self._local.conexion.execute('INSERT INTO centinela_app.simulaciones(id,contenido) VALUES(%s,%s)',
                                            (uuid.uuid4(),Jsonb(self._snapshot())))
            auditoria = self.bitacora if self.persistente else []
            self._cargar()
            self.bitacora = auditoria
            if dia:
                self.fecha_simulada = dia
                futuras = [a for a in self.alertas.values() if a.fecha_simulada > dia]
                for alerta in futuras:
                    del self.alertas[alerta.alert_id]
                    self.paquetes.pop(alerta.alert_id, None)
            self.registrar("simulacion_reiniciada", None, {"fecha_simulada": self.fecha_simulada.isoformat()})
            return self.fecha_simulada

    # --- verificación de resultado
    def fecha_ejecucion(self, alert_id: str) -> date | None:
        return next((date.fromisoformat(r["fecha_simulada"]) for clave, r in self.sandbox.items()
                     if clave.startswith(f"{alert_id}:") and "fecha_simulada" in r), None)

    def _revisar_resultados(self, hasta: date, monitor: Monitor) -> list[tuple[str, Revision]]:
        revisiones = []
        for alerta in list(self.alertas.values()):
            ejecucion = self.fecha_ejecucion(alerta.alert_id)
            if alerta.estado != EstadoAlerta.ejecutada or ejecucion is None:
                continue
            hechos = {s.horizonte_dias for s in self.verificaciones.get(alerta.alert_id, [])}
            for horizonte in HORIZONTES:
                if horizonte in hechos or ejecucion + timedelta(days=horizonte) > hasta:
                    continue
                revision = monitor(alerta, ejecucion, horizonte)
                if revision is None:
                    break
                revisiones.append((alerta.alert_id, revision))
                if revision[0].resultado != ResultadoSeguimiento.en_curso:
                    break
        return revisiones

    def _aplicar_seguimiento(self, alert_id: str, seguimiento: VerificacionResultado, consultas: list[ConsultaRegistrada]) -> None:
        for consulta in consultas:
            self.consultas[consulta.query_id] = consulta
        self.verificaciones.setdefault(alert_id, []).append(seguimiento)
        self.registrar("resultado_verificado", alert_id, seguimiento.model_dump(mode="json"))
        if seguimiento.resultado != ResultadoSeguimiento.en_curso:
            self.cambiar_estado(alert_id, EstadoAlerta(seguimiento.resultado.value), "monitor")
        self.publicar("resultado_verificado", {"alert_id": alert_id, "horizonte_dias": seguimiento.horizonte_dias,
                                               "resultado": seguimiento.resultado})

    # --- alertas
    def _abierta(self, tipo: TipoAlerta, clave_causa: str) -> Alerta | None:
        return next((a for a in self.alertas.values()
                     if a.tipo == tipo and a.clave_causa == clave_causa and a.estado not in CERRADAS), None)

    def _fusionar(self, alerta: Alerta, deteccion: Deteccion) -> None:
        fusion = deteccion.fusion
        for consulta in deteccion.consultas:
            self.consultas[consulta.query_id] = consulta
        nombres = {m.nombre for m in fusion.metricas}
        alerta.metricas = [m for m in alerta.metricas if m.nombre not in nombres] + fusion.metricas
        alerta.evidence_refs = [*alerta.evidence_refs, *(c.query_id for c in deteccion.consultas)]
        alerta.politica_refs = [*alerta.politica_refs, *(p for p in fusion.politica_refs if p not in alerta.politica_refs)]
        alerta.severidad = max(alerta.severidad, fusion.severidad, key=GRAVEDAD.index)
        alerta.alertas_agrupadas += 1
        self.fusionadas.add((deteccion.tipo, deteccion.clave_causa))
        self.registrar("alerta_fusionada", alerta.alert_id, {"tipo": deteccion.tipo, "clave_causa": deteccion.clave_causa})
        self.publicar("alerta_fusionada", {"alert_id": alerta.alert_id, "tipo": deteccion.tipo})

    def _agregar(self, deteccion: Deteccion) -> Alerta | None:
        # ponytail: una alerta por causa en cada simulación, aunque se haya rechazado; reabrirla cuando el problema
        # vuelva tras resolverse llega con la verificación de resultado.
        causa = (deteccion.tipo, deteccion.clave_causa)
        if causa in self.fusionadas or any((a.tipo, a.clave_causa) == causa for a in self.alertas.values()):
            return None
        if deteccion.suprimida_por and self._abierta(*deteccion.suprimida_por):
            return None  # una alerta abierta ya cubre el caso (plan, sección 8: Bandeja si hay tendencia)
        if deteccion.fusion and (destino := self._abierta(deteccion.fusion.tipo, deteccion.fusion.clave_causa)):
            self._fusionar(destino, deteccion)
            return None
        numeros = [int(m[1]) for a in self.alertas if (m := re.fullmatch(r"A-(\d+)", a))]
        alerta = deteccion.armar(f"A-{max(numeros, default=0) + 1:04d}")
        for consulta in deteccion.consultas:
            self.consultas[consulta.query_id] = consulta
        self.alertas[alerta.alert_id] = alerta
        self.registrar("alerta_creada", alerta.alert_id, {
            "tipo": alerta.tipo, "clave_causa": alerta.clave_causa, "detector": alerta.detector.model_dump()})
        return alerta

    def cambiar_estado(self, alert_id: str, hacia: EstadoAlerta, actor: str) -> Alerta:
        with self._candado:
            alerta = self.alertas[alert_id]
            if not transicion_valida(alerta.estado, hacia):
                raise TransicionInvalida(f"No se puede pasar de {alerta.estado} a {hacia}")
            desde = alerta.estado
            alerta.estado = hacia
            alerta.historial_estados.append(CambioEstado(estado=hacia, actor=actor, en=_ahora()))
            self.registrar("cambio_estado", alert_id, {"desde": desde, "hacia": hacia, "actor": actor})
        self.publicar("alerta_estado", {"alert_id": alert_id, "desde": desde, "hacia": hacia})
        return alerta

    def decidir(self, alert_id: str, decision: DecisionHumana) -> Alerta:
        with self._candado:
            if self.alertas[alert_id].estado != EstadoAlerta.propuesta:
                raise TransicionInvalida("Solo se decide sobre alertas en estado propuesta")
            paquete=self.paquetes.get(alert_id)
            if paquete and decision.version_paquete is not None and decision.version_paquete!=paquete.version_paquete:
                raise TransicionInvalida('La versión del paquete cambió; revise la propuesta actual')
            if self.alertas[alert_id].cerrada_por_recompra and decision.decision!='rechazar':
                raise TransicionInvalida('El cliente ya recompró; esta propuesta quedó obsoleta')
            hacia = EstadoAlerta.rechazada if decision.decision == TipoDecision.rechazar else EstadoAlerta.aprobada
            alerta = self.cambiar_estado(alert_id, hacia, actor=decision.usuario)
            self.registrar("decision_humana", alert_id, decision.model_dump(mode="json"))
            self.decisiones.append({'decision_id':uuid.uuid4().hex,'alert_id':alert_id,
                'fecha_simulada':str(self.fecha_simulada),'version_paquete':paquete.version_paquete if paquete else None,
                'accion_recomendada':paquete.recomendacion.estratega_accion_id if paquete else None,
                **decision.model_dump(mode='json')})
            return alerta

    # --- memoria de decisiones
    @staticmethod
    def _clave_memoria(alerta: Alerta) -> str:
        return f"{alerta.tipo}:{alerta.entidad.entidad_id}"

    def recordar_rechazo(self, alerta: Alerta, motivo: str) -> None:
        with self._candado:
            previo = RechazoPrevio(alert_id=alerta.alert_id, motivo=motivo, decidido_en=_ahora())
            self.memoria.setdefault(self._clave_memoria(alerta), []).append(previo)

    def rechazos(self, alerta: Alerta) -> list[RechazoPrevio]:
        return list(self.memoria.get(self._clave_memoria(alerta), []))

    # --- bitácora encadenada
    def registrar_uso_ia(self, datos: dict[str, Any]) -> None:
        """Si la base no está disponible, el uso queda en el log: perder el registro es mejor que perder la respuesta
        ya pagada del modelo."""
        try:
            with self.transaccion():
                self.registrar('consumo_ia', None, datos)
        except psycopg.Error:
            log.warning('No se pudo registrar el consumo de IA: %s', datos, exc_info=True)
            return
        self.publicar('consumo_ia', {'proveedor': datos['proveedor']})

    def registrar(self, tipo: str, alert_id: str | None, datos: dict[str, Any]) -> EventoBitacora:
        with self._candado:
            anterior = self.bitacora[-1].huella if self.bitacora else HUELLA_INICIAL
            cuerpo = {"secuencia": len(self.bitacora) + 1, "tipo": tipo, "alert_id": alert_id, "datos": datos, "en": _ahora()}
            evento = EventoBitacora(**cuerpo, huella_anterior=anterior, huella=_huella(anterior, cuerpo))
            self.bitacora.append(evento)
            return evento

    def bitacora_integra(self) -> bool:
        anterior = HUELLA_INICIAL
        for e in self.bitacora:
            cuerpo = e.model_dump(exclude={"huella_anterior", "huella"})
            if e.huella_anterior != anterior or e.huella != _huella(anterior, cuerpo):
                return False
            anterior = e.huella
        return True

    # --- eventos en vivo
    def suscribir(self) -> asyncio.Queue:
        cola: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._suscriptores[cola] = asyncio.get_running_loop()
        return cola

    def desuscribir(self, cola: asyncio.Queue) -> None:
        self._suscriptores.pop(cola, None)

    def publicar(self, evento: str, datos: dict[str, Any]) -> None:
        # Puede llamarse desde el hilo del grafo: cada cola se alimenta dentro de su propio event loop.
        for cola, loop in list(self._suscriptores.items()):
            try:
                loop.call_soon_threadsafe(self._encolar, cola, (evento, datos))
            except RuntimeError:
                self.desuscribir(cola)

    def _encolar(self, cola: asyncio.Queue, item: tuple[str, dict[str, Any]]) -> None:
        try:
            cola.put_nowait(item)
        except asyncio.QueueFull:
            self.desuscribir(cola)
