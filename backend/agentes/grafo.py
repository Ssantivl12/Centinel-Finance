"""Grafo de orquestación (spec 2026-10-02): evidencia, Analista, verificación, Estratega, decisor, paquete y pausa."""

import operator
import time
from types import SimpleNamespace
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timezone
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from agentes import ejecutor, roles
from agentes.vigencia import validar_contexto, usa_sql, huella_cartera
from agentes.errores import FalloAgente
from agentes.escenarios import ESCENARIOS, Escenario
from agentes.modelos import MODELO_RAPIDO, MODELO_RAZONAR, ClienteModelo, Respuesta
from agentes.politicas import Extracto, tiene_instrucciones, vigentes
from agentes.recuperacion_politicas import recuperar
from agentes.jev import ClienteJev, Evaluador, evaluar_propuesta
from agentes.memoria import memoria, texto as texto_memoria
from agentes.verificador import permitidos_globales, verificar_analisis, verificar_textos
from agentes.planes import componer
from contratos.alerta import Alerta, Confianza, EstadoAlerta
from contratos.consulta import ConsultaRegistrada
from contratos.paquete import (
    Afirmacion, Alternativa, Causa, ConfianzaGlobal, Decisor, DecisionHumana, DecisionPackage, EvaluacionBeneficio,
    EvaluacionOpciones,
    PoliticaAplicable,
    Probabilidad, ProveedorDecisor, Recomendacion, ResultadoVerificacion, TipoDecision, Trazas, Verificacion,
)
from plataforma.almacen import Almacen

MAX_INTENTOS = 2
UMBRAL_DECISOR = 0.7
VALOR_NIVEL = {"alta": 0.85, "media": 0.6, "baja": 0.35}
BAJAR = {"alta": "media", "media": "baja", "baja": "baja"}
PROBABILIDADES = ("probabilidad_accion", "probabilidad_cumple", "probabilidad_evidencia")


class EstadoGrafo(TypedDict, total=False):
    alert_id: str
    hilo: str
    consultas: dict[str, dict[str, Any]]
    politicas_contexto: list[dict[str, Any]]
    analisis: dict[str, Any] | None
    mensajes_analista: list[dict[str, Any]]
    fallas_analisis: list[str]
    intentos_analista: int
    cifras_analisis: int
    alternativas: list[dict[str, Any]]
    redaccion: dict[str, Any] | None
    mensajes_estratega: list[dict[str, Any]]
    fallas_estrategia: list[str]
    intentos_estratega: int
    cifras_estrategia: int
    decisor: dict[str, Any] | None
    uso: Annotated[list[dict[str, Any]], operator.add]
    decision: dict[str, Any]
    resultado: dict[str, Any]


@dataclass
class Dependencias:
    cliente_ia: ClienteModelo
    almacen: Almacen
    evidencia: Callable[[Alerta, Escenario], list[ConsultaRegistrada]]
    jev: Evaluador | None = None
    checkpointer: Any = None


def _uso(respuesta: Respuesta) -> dict[str, Any]:
    return {"modelo": respuesta.modelo, "tokens_entrada": respuesta.tokens_entrada,
            "tokens_salida": respuesta.tokens_salida, "costo_usd": respuesta.costo_usd}


def _paso(dep: Dependencias, nombre: str, funcion: Callable[[EstadoGrafo], dict[str, Any]]):
    """Publica inicio, fin o error de cada nodo para que el Detalle muestre a los agentes trabajando."""
    def nodo(estado: EstadoGrafo) -> dict[str, Any]:
        base = {"alert_id": estado["alert_id"], "nodo": nombre}
        dep.almacen.publicar("paso_agente", {**base, "estado": "inicio"})
        inicio = time.perf_counter()
        try:
            if nombre in ('evidencia','analista','estratega','decisor'):
                with dep.almacen.transaccion():
                    if dep.almacen.hilos.get(estado['alert_id']) != estado['hilo']:
                        raise FalloAgente('analisis_obsoleto','El análisis fue reemplazado')
                salida = funcion(estado)
                with dep.almacen.transaccion():
                    if dep.almacen.hilos.get(estado['alert_id']) != estado['hilo']:
                        raise FalloAgente('analisis_obsoleto','El análisis fue reemplazado')
                    for tipo, datos in salida.pop('_eventos', []):
                        dep.almacen.registrar(tipo, estado['alert_id'], datos)
                    for q in salida.pop('_consultas', []):
                        dep.almacen.consultas[q.query_id]=q
            else:
                with dep.almacen.transaccion():
                    if dep.almacen.hilos.get(estado['alert_id']) != estado['hilo']:
                        raise FalloAgente('analisis_obsoleto','El análisis fue reemplazado')
                    salida = funcion(estado)
        except Exception as error:
            dep.almacen.publicar("paso_agente", {**base, "estado": "error", "detalle": str(error)})
            raise
        dep.almacen.publicar("paso_agente", {**base, "estado": "fin",
                                             "duracion_ms": round((time.perf_counter() - inicio) * 1000)})
        return salida
    return nodo


def crear_grafo(dep: Dependencias):
    def alerta_de(estado: EstadoGrafo) -> Alerta:
        return dep.almacen.alertas[estado["alert_id"]]

    def escenario_de(estado: EstadoGrafo) -> Escenario:
        a = alerta_de(estado)
        e = ESCENARIOS[a.tipo]
        if 'politicas_contexto' in estado:
            return replace(e, politicas=tuple(Extracto(**{**p, 'vigente_desde': date.fromisoformat(p['vigente_desde'])})
                                               for p in estado['politicas_contexto']))
        return replace(e, politicas=vigentes(e.politicas, a.fecha_simulada))

    def consultas_de(estado: EstadoGrafo) -> dict[str, ConsultaRegistrada]:
        return {q: ConsultaRegistrada.model_validate(c) for q, c in estado["consultas"].items()}

    def alternativas_de(estado: EstadoGrafo) -> list[Alternativa]:
        return [Alternativa.model_validate(a) for a in estado["alternativas"]]

    def evidencia(estado: EstadoGrafo) -> dict[str, Any]:
        alerta, escenario = alerta_de(estado), escenario_de(estado)
        eventos=[]
        politicas, traza = recuperar(alerta, escenario.politicas)
        if traza is not None:
            eventos.append(('politicas_recuperadas',traza))
        consultas = dep.evidencia(alerta, replace(escenario, politicas=politicas))
        uso = []
        investigar = getattr(dep.evidencia, 'investigar', None)
        if alerta_de(estado).tipo == 'cliente_en_fuga' and investigar:
            auditor=SimpleNamespace(alertas=dict(dep.almacen.alertas),
                registrar=lambda tipo, aid, datos:eventos.append((tipo,datos)))
            adicionales, uso = investigar(alerta_de(estado), consultas, dep.cliente_ia, auditor)
            consultas.extend(adicionales)
        return {"consultas": {c.query_id: c.model_dump(mode="json") for c in consultas}, "uso": uso,
                '_eventos':eventos, '_consultas':consultas,
                "politicas_contexto": [{**asdict(p), 'vigente_desde': p.vigente_desde.isoformat()} for p in politicas]}

    def analista(estado: EstadoGrafo) -> dict[str, Any]:
        alerta = alerta_de(estado)
        mensajes = estado.get("mensajes_analista") or [{"role": "user", "content": roles.prompt_analista(
            alerta, escenario_de(estado), list(consultas_de(estado).values()), dep.almacen.rechazos(alerta),
            texto_memoria(memoria(dep.almacen, alerta)[0]))}]
        if estado.get("fallas_analisis"):
            mensajes = roles.con_reintento(mensajes, estado.get("analisis"), estado["fallas_analisis"])
        base = {"mensajes_analista": mensajes, "intentos_analista": estado.get("intentos_analista", 0) + 1}
        try:
            respuesta = dep.cliente_ia.estructurado(modelo=MODELO_RAZONAR, sistema=roles.SISTEMA_ANALISTA,
                                                mensajes=mensajes, esquema=roles.esquema_analisis(alerta.tipo))
        except FalloAgente as fallo:
            if fallo.codigo != "respuesta_invalida":
                raise
            return {**base, "analisis": None, "fallas_analisis": [fallo.mensaje]}
        return {**base, "analisis": respuesta.datos.model_dump(mode='json'), "fallas_analisis": [], "uso": [_uso(respuesta)]}

    def verificar_analisis_nodo(estado: EstadoGrafo) -> dict[str, Any]:
        if estado.get("analisis") is None:
            return {}
        total, fallas = verificar_analisis(estado["analisis"], consultas_de(estado),
                                           [e.texto for e in escenario_de(estado).politicas], estricto=True)
        return {"fallas_analisis": fallas, "cifras_analisis": total}

    def ruta_analisis(estado: EstadoGrafo) -> str:
        if not estado.get("fallas_analisis"):
            return "estratega"
        return "analista" if estado.get("intentos_analista", 0) < MAX_INTENTOS else "insuficiente"

    def estratega(estado: EstadoGrafo) -> dict[str, Any]:
        alerta, escenario = alerta_de(estado), escenario_de(estado)
        alternativas = escenario.alternativas(consultas_de(estado))
        if not alternativas:
            return {"alternativas": [], "redaccion": None, "intentos_estratega": MAX_INTENTOS,
                    "fallas_estrategia": ["La política no permite acciones para este caso con la evidencia actual"]}
        mensajes = estado.get("mensajes_estratega") or [{"role": "user", "content": roles.prompt_estratega(
            alerta, escenario, estado["analisis"], alternativas, dep.almacen.rechazos(alerta),
            texto_memoria(*memoria(dep.almacen, alerta)))}]
        if estado.get("fallas_estrategia"):
            mensajes = roles.con_reintento(mensajes, estado.get("redaccion"), estado["fallas_estrategia"])
        base = {"alternativas": [a.model_dump(mode="json") for a in alternativas], "mensajes_estratega": mensajes,
                "intentos_estratega": estado.get("intentos_estratega", 0) + 1}
        try:
            respuesta = dep.cliente_ia.estructurado(
                modelo=MODELO_RAZONAR, sistema=roles.SISTEMA_ESTRATEGA, mensajes=mensajes,
                esquema=roles.esquema_redaccion([a.accion_id for a in alternativas],
                                               [a.accion_id for a in alternativas if a.pasos]))
        except FalloAgente as fallo:
            if fallo.codigo != "respuesta_invalida":
                raise
            return {**base, "redaccion": None, "fallas_estrategia": [fallo.mensaje]}
        redaccion=respuesta.datos.model_dump()
        if redaccion.get('planes'):
            try:
                alternativas=componer(alternativas,redaccion['planes'])
                redaccion['accion_recomendada']=alternativas[redaccion['plan_recomendado']].accion_id
            except (ValueError,IndexError) as exc:
                return {**base,'redaccion':None,'fallas_estrategia':[str(exc)],'uso':[_uso(respuesta)]}
        else:
            alternativas=sorted(alternativas,key=lambda a:a.accion_id!=redaccion['accion_recomendada'])[:3]
        return {**base, 'alternativas':[a.model_dump(mode='json') for a in alternativas],
                "redaccion": redaccion, "fallas_estrategia": [], "uso": [_uso(respuesta)]}

    def verificar_estrategia_nodo(estado: EstadoGrafo) -> dict[str, Any]:
        redaccion = estado.get("redaccion")
        if redaccion is None:
            return {}
        permitidos = permitidos_globales(
            consultas_de(estado), [e.texto for e in escenario_de(estado).politicas],
            extra=[*(a["impacto_esperado"]["monto_cop"] for a in estado["alternativas"]
                     if a["impacto_esperado"]["monto_cop"] is not None),
                   *(n for h in memoria(dep.almacen, alerta_de(estado))[1]
                     for n in (h.recomendada, h.aprobada, h.editada, h.rechazada, h.resuelta, h.sin_resolver))])
        total, fallas = verificar_textos([redaccion["resumen"], *redaccion["riesgos"]], permitidos)
        return {"fallas_estrategia": [f"«{x}» no aparece en ninguna consulta, política ni impacto" for x in fallas],
                "cifras_estrategia": total}

    def ruta_estrategia(estado: EstadoGrafo) -> str:
        if not estado.get("fallas_estrategia"):
            return "decisor"
        return "estratega" if estado.get("intentos_estratega", 0) < MAX_INTENTOS else "insuficiente"

    def decisor(estado: EstadoGrafo) -> dict[str, Any]:
        alerta, alternativas = alerta_de(estado), alternativas_de(estado)
        escenario = escenario_de(estado)
        eventos=[]
        motivo_fallback = None
        contexto, preguntas = (escenario.preguntas_jev(alternativas, consultas_de(estado))
                               if escenario.preguntas_jev else (None, None))
        if dep.jev:
            try:
                datos = evaluar_propuesta(dep.jev, alerta, estado['analisis'], alternativas, escenario.politicas,
                                          contexto, preguntas)
                extra = datos.pop('respuestas_extra', {})
                if preguntas:
                    datos['evaluacion_opciones'] = {
                        'proveedor': 'jev', 'modelo': datos['modelo'], 'probabilidad_peligro': extra.get('peligro'),
                        'opciones': [{'accion_id': a.accion_id, 'probabilidad_exito': extra[f'exito:{a.accion_id}'],
                                      'probabilidad_riesgo': extra[f'riesgo:{a.accion_id}']} for a in alternativas]}
                return {'decisor': datos, 'uso': [datos['uso']], '_eventos':[('jev_evaluado',datos)]}
            except FalloAgente as fallo:
                motivo_fallback = fallo.codigo
                eventos.append(('jev_fallback',{'codigo':fallo.codigo}))
        prompt = roles.prompt_decisor(alerta, escenario, estado["analisis"], alternativas, estado["redaccion"],
                                      contexto, preguntas)
        try:
            respuesta = dep.cliente_ia.estructurado(
                modelo=MODELO_RAPIDO, sistema=roles.SISTEMA_DECISOR, mensajes=[{"role": "user", "content": prompt}],
                esquema=roles.esquema_decisor([a.accion_id for a in alternativas], bool(preguntas)), max_tokens=2000)
        except FalloAgente as fallo:
            return {"decisor": None, '_eventos':[*eventos,('decisor_no_disponible',{'codigo':fallo.codigo,'mensaje':fallo.mensaje})]}
        datos = respuesta.datos.model_dump()
        datos['modelo'] = respuesta.modelo
        datos['motivo_fallback'] = motivo_fallback
        evaluadas = [datos.get('probabilidad_peligro', 0), *(x for o in datos.get('opciones', [])
                                                            for x in (o['probabilidad_exito'], o['probabilidad_riesgo']))]
        if not all(0 <= datos[p] <= 1 for p in PROBABILIDADES) or not all(0 <= x <= 1 for x in evaluadas):
            return {"decisor": None, "uso": [_uso(respuesta)], '_eventos':[*eventos,('decisor_no_disponible',{'codigo':'probabilidades_fuera_de_rango'})]}
        if preguntas:
            datos['evaluacion_opciones'] = {'proveedor': 'alternativa', 'modelo': respuesta.modelo,
                                            'probabilidad_peligro': datos.pop('probabilidad_peligro'), 'opciones': datos.pop('opciones')}
        return {"decisor": datos, "uso": [_uso(respuesta)], '_eventos':eventos}

    def empaquetar(estado: EstadoGrafo) -> dict[str, Any]:
        alerta, escenario = alerta_de(estado), escenario_de(estado)
        if alerta.estado != EstadoAlerta.en_analisis or alerta.estado_episodio not in ('activo', 'en_observacion'):
            raise FalloAgente('contexto_obsoleto', 'El episodio cambió durante la investigación')
        if alerta.fecha_simulada != dep.almacen.fecha_simulada:
            raise FalloAgente('contexto_obsoleto', 'La fecha de corte cambió durante la investigación; vuelva a analizar')
        fuente = getattr(dep.evidencia, 'fuente', None)
        if usa_sql(alerta, dep.evidencia):
            alerta.data_version = huella_cartera(consultas_de(estado).values())
        elif alerta.data_version and fuente and fuente(alerta.fecha_simulada).version != alerta.data_version:
            raise FalloAgente('contexto_obsoleto', 'Los datos cambiaron durante la investigación; vuelva a analizar')
        analisis, redaccion, crudo = estado["analisis"], estado["redaccion"], estado.get("decisor")
        precedentes, historial = memoria(dep.almacen, alerta)
        sospechosos = set(crudo["extractos_con_instrucciones"]) if crudo else set()
        respuesta_decisor = None
        if crudo:
            respuesta_decisor = Decisor(
                proveedor=crudo.get('proveedor', ProveedorDecisor.alternativa), accion_id=crudo["accion_id"],
                confidence=crudo.get('confidence'), probabilidades=crudo.get('probabilidades', {}),
                modelo=crudo.get('modelo'), motivo_fallback=crudo.get('motivo_fallback'),
                probabilidad=crudo["probabilidad_accion"],
                cumple_politica=Probabilidad(valor=crudo["cumple_politica"], probabilidad=crudo["probabilidad_cumple"]),
                evidencia_suficiente=Probabilidad(valor=crudo["evidencia_suficiente"],
                                                  probabilidad=crudo["probabilidad_evidencia"]),
                urgencia=crudo["urgencia"])
        recomendada = redaccion["accion_recomendada"]
        evaluacion = EvaluacionOpciones(**crudo['evaluacion_opciones']) if crudo and crudo.get('evaluacion_opciones') else None
        discrepancia = respuesta_decisor is not None and (
            respuesta_decisor.accion_id != recomendada or respuesta_decisor.probabilidad < UMBRAL_DECISOR
            or not respuesta_decisor.cumple_politica.valor or not respuesta_decisor.evidencia_suficiente.valor
            or (evaluacion is not None and evaluacion.probabilidad_peligro is not None and evaluacion.probabilidad_peligro < .5))
        nivel = analisis["causa"]["confianza"]
        nivel_global = BAJAR[nivel] if respuesta_decisor is None or discrepancia else nivel
        uso = estado.get("uso", [])
        cifras = estado.get("cifras_analisis", 0) + estado.get("cifras_estrategia", 0)
        paquete = DecisionPackage(
            alert_id=alerta.alert_id,
            version_paquete=dep.almacen.paquetes[alerta.alert_id].version_paquete + 1 if alerta.alert_id in dep.almacen.paquetes else 1,
            fecha_corte=alerta.fecha_simulada, data_version=alerta.data_version,
            evidencia_faltante=analisis.get('evidencia_faltante', []), alertas_relacionadas=alerta.relacionadas,
            resumen=redaccion["resumen"],
            que_paso=analisis["que_paso"],
            causa=Causa(texto=analisis["causa"]["texto"],
                        estado=analisis['causa'].get('estado', 'hipotesis'),
                        confianza=Confianza(valor=None if alerta.tipo=='cliente_en_fuga' else VALOR_NIVEL[nivel], nivel=nivel, motivo="Declarada por el Analista, no calibrada"),
                        query_ids=analisis["causa"]["query_ids"]),
            afirmaciones=[Afirmacion(**a) for a in analisis["afirmaciones"]],
            politica_aplicable=[PoliticaAplicable(codigo=e.codigo, seccion=e.seccion, extracto=e.texto,
                                                  version=e.version, vigente_desde=e.vigente_desde,
                                                  documento_hash=e.huella,
                                                  chunk_id=e.chunk_id,
                                                  marcado_sospechoso=tiene_instrucciones(e.texto) or e.chunk_id in sospechosos)
                                for e in escenario.politicas],
            alternativas=alternativas_de(estado),
            recomendacion=Recomendacion(estratega_accion_id=recomendada, decisor=respuesta_decisor,
                                        discrepancia=discrepancia,
                                        confianza_global=ConfianzaGlobal(valor=None if alerta.tipo=='cliente_en_fuga' else VALOR_NIVEL[nivel_global], nivel=nivel_global)),
            riesgos_y_supuestos=[*analisis["riesgos_y_supuestos"], *redaccion["riesgos"]],
            memoria_aplicada=dep.almacen.rechazos(alerta),
            precedentes=precedentes, historial_acciones=historial,
            evaluacion_opciones=evaluacion,
            evaluacion_beneficio=EvaluacionBeneficio(**analisis["evaluacion_beneficio"])
                if analisis.get("evaluacion_beneficio") else None,
            verificacion=Verificacion(cifras_verificadas=cifras, resultado=ResultadoVerificacion.ok),
            trazas=Trazas(trace_id=f"local-{estado['hilo']}", modelos=sorted({u["modelo"] for u in uso}),
                          prompt_version=roles.PROMPT_VERSION,
                          tokens=sum(u["tokens_entrada"] + u["tokens_salida"] for u in uso),
                          costo_usd=None if any(u["costo_usd"] is None for u in uso) else
                          round(sum(u["costo_usd"] for u in uso), 6)),
            creado_en=datetime.now(timezone.utc),
        )
        dep.almacen.paquetes[alerta.alert_id] = paquete
        dep.almacen.cambiar_estado(alerta.alert_id, EstadoAlerta.propuesta, "orquestador")
        dep.almacen.registrar("paquete_generado", alerta.alert_id, {
            "version_paquete": paquete.version_paquete, "data_version": paquete.data_version,
            "fecha_corte": str(paquete.fecha_corte), "query_ids": list(estado["consultas"]),
            "modelos": paquete.trazas.modelos, "tokens": paquete.trazas.tokens, "costo_usd": paquete.trazas.costo_usd,
            "cifras_verificadas": cifras, "discrepancia": discrepancia})
        return {}

    def insuficiente(estado: EstadoGrafo) -> dict[str, Any]:
        fallas = estado.get("fallas_estrategia") or estado.get("fallas_analisis") or []
        dep.almacen.cambiar_estado(estado["alert_id"], EstadoAlerta.evidencia_insuficiente, "orquestador")
        dep.almacen.registrar("evidencia_insuficiente", estado["alert_id"], {"fallas": fallas})
        return {}

    def aprobacion(estado: EstadoGrafo) -> dict[str, Any]:
        return {"decision": interrupt({"alert_id": estado["alert_id"]})}

    def ejecutar(estado: EstadoGrafo) -> dict[str, Any]:
        alerta = alerta_de(estado)
        decision = DecisionHumana.model_validate(estado["decision"])
        if decision.decision == TipoDecision.rechazar:
            dep.almacen.recordar_rechazo(alerta, decision.motivo)
            dep.almacen.registrar("rechazo_memorizado", alerta.alert_id, {"motivo": decision.motivo})
            return {"resultado": {"rechazada": True}}
        alternativa = next((a for a in dep.almacen.paquetes[alerta.alert_id].alternativas if a.accion_id == decision.accion_id), None)
        parametros = decision.parametros or (alternativa.parametros if alternativa else {})
        try:
            if alternativa is None:
                raise ejecutor.AccionNoPermitida(f"La acción {decision.accion_id} no está entre las alternativas")
            if decision.decision != TipoDecision.aprobar or alerta.estado != EstadoAlerta.aprobada:
                raise ejecutor.AccionNoPermitida('Se necesita una aprobación humana registrada')
            if parametros != alternativa.parametros:
                raise ejecutor.AccionNoPermitida('Los parámetros deben coincidir con la versión aprobada')
            ejecutor.validar(alternativa, parametros)
            if decision.rol not in alternativa.roles_permitidos:
                raise ejecutor.AccionNoPermitida("Rol no permitido")
            validar_contexto(alerta, dep.almacen.paquetes[alerta.alert_id], decision,
                             dep.almacen.fecha_simulada, dep.evidencia)
        except ejecutor.AccionNoPermitida as error:
            dep.almacen.cambiar_estado(alerta.alert_id, EstadoAlerta.propuesta, "guardrails")
            dep.almacen.registrar("accion_bloqueada", alerta.alert_id, {"accion_id": decision.accion_id, "motivo": str(error)})
            return {"resultado": {"bloqueada": str(error)}}
        resultado = ejecutor.ejecutar(dep.almacen, alerta, alternativa, parametros, consultas_de(estado))
        resultado['aprobado_por'] = decision.usuario
        resultado['rol_aprobador'] = decision.rol
        resultado['parametros'] = parametros
        dep.almacen.cambiar_estado(alerta.alert_id, EstadoAlerta.ejecutada, "ejecutor")
        dep.almacen.registrar("accion_ejecutada", alerta.alert_id, resultado)
        return {"resultado": resultado}

    def ruta_ejecucion(estado: EstadoGrafo) -> str:
        return "aprobacion" if "bloqueada" in estado.get("resultado", {}) else END

    grafo = StateGraph(EstadoGrafo)
    for nombre, funcion in [("evidencia", evidencia), ("analista", analista), ("verificar_analisis", verificar_analisis_nodo),
                            ("estratega", estratega), ("verificar_estrategia", verificar_estrategia_nodo),
                            ("decisor", decisor), ("empaquetar", empaquetar), ("insuficiente", insuficiente),
                            ("ejecutar", ejecutar)]:
        grafo.add_node(nombre, _paso(dep, nombre, funcion))
    grafo.add_node("aprobacion", aprobacion)
    grafo.add_edge(START, "evidencia")
    grafo.add_edge("evidencia", "analista")
    grafo.add_edge("analista", "verificar_analisis")
    grafo.add_conditional_edges("verificar_analisis", ruta_analisis, ["estratega", "analista", "insuficiente"])
    grafo.add_edge("estratega", "verificar_estrategia")
    grafo.add_conditional_edges("verificar_estrategia", ruta_estrategia, ["decisor", "estratega", "insuficiente"])
    grafo.add_edge("decisor", "empaquetar")
    grafo.add_edge("empaquetar", "aprobacion")
    grafo.add_edge("aprobacion", "ejecutar")
    grafo.add_conditional_edges("ejecutar", ruta_ejecucion, ["aprobacion", END])
    grafo.add_edge("insuficiente", END)
    return grafo.compile(checkpointer=dep.checkpointer or InMemorySaver())
