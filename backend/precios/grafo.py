"""Flujo del dominio en LangGraph: evidencia → analista ⇄ verificador → estrategia → verificador → pausa.

    alerta ─► [Evidencia] ─► [Analista] ─► [Verificar] ─(falla, 1 reintento)─► [Analista]
                                               │ ok (o plantilla tras el reintento)
                                               ▼
                                         [Estrategia] ─► [Paquete + verificación final] ─► pausa: humano decide

El backend de agentes puede montar estos nodos como subgrafo del grafo principal (con su checkpointer);
`procesar()` los corre solos. `regenerar()` es el "volver al paso anterior": repite solo la estrategia con
condiciones nuevas del humano (alza máxima, margen objetivo) y sube `version_paquete`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from contratos.alerta import Alerta, Confianza, NivelConfianza
from contratos.consulta import ConsultaRegistrada
from contratos.paquete import (Afirmacion, Alternativa, Causa, ConfianzaGlobal, DecisionPackage, PoliticaAplicable,
                               Recomendacion, ResultadoVerificacion, Trazas)
from precios import acciones, agentes, config, politicas
from precios.consultas import Registro


class Estado(TypedDict, total=False):
    reg: Registro
    alerta: Alerta
    restricciones: dict
    textos_externos: dict[str, str]
    version: int
    evidencia: list[ConsultaRegistrada]
    politicas: list[PoliticaAplicable]
    analisis: dict
    motor_analista: str
    intentos: int
    error_verificacion: str | None
    alternativas: list[Alternativa]
    simulacion: dict | None
    estrategia: dict
    uso: agentes.Uso
    paquete: DecisionPackage


def _nivel(v: float) -> NivelConfianza:
    return NivelConfianza.alta if v >= 0.8 else NivelConfianza.media if v >= 0.5 else NivelConfianza.baja


def _afirmaciones(crudas: list[dict]) -> list[Afirmacion]:
    out = []
    for a in crudas or []:
        try:
            out.append(Afirmacion(texto=a["texto"], valores=[float(v) for v in a.get("valores", [])],
                                  query_id=a["query_id"]))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def nodo_evidencia(s: Estado) -> Estado:
    return {"evidencia": agentes.recolectar_evidencia(s["reg"], s["alerta"]),
            "politicas": politicas.para_alerta(s["alerta"].tipo), "intentos": 0, "uso": s.get("uso") or agentes.Uso()}


def nodo_analista(s: Estado) -> Estado:
    datos = agentes.datos_para_modelo(s["alerta"], s["evidencia"], s["politicas"])
    if s.get("textos_externos"):
        datos["texto_externo"] = s["textos_externos"]
    salida = agentes.llamar(agentes.SYSTEM_ANALISTA, datos, agentes.TOOL_ANALISTA, s["uso"], s.get("error_verificacion"))
    if salida:
        return {"analisis": salida, "motor_analista": s["uso"].modelos[-1] if s["uso"].modelos else "modelo", "intentos": s["intentos"] + 1}
    return {"analisis": agentes.analisis_plantilla(s["alerta"], s["evidencia"]), "motor_analista": "plantilla",
            "intentos": s["intentos"] + 1}


def nodo_verificar_analisis(s: Estado) -> Estado:
    a = s["analisis"]
    consultas = {c.query_id: c for c in s["evidencia"]}
    v = agentes.verificar([a.get("causa", ""), a.get("que_paso", "")] + list(a.get("riesgos_y_supuestos", [])),
                          _afirmaciones(a.get("afirmaciones")), consultas,
                          extra=s["alerta"].model_dump(mode="json"), politicas=s["politicas"])
    if v.resultado == ResultadoVerificacion.ok and _afirmaciones(a.get("afirmaciones")):
        return {"error_verificacion": None}
    error = "; ".join(v.cifras_no_verificadas[:5]) or "sin afirmaciones válidas"
    if s["motor_analista"] != "plantilla" and s["intentos"] >= 2:
        plantilla = agentes.analisis_plantilla(s["alerta"], s["evidencia"])
        plantilla["riesgos_y_supuestos"] = plantilla["riesgos_y_supuestos"] + [
            "El texto del analista se generó con plantilla porque el modelo no pasó el verificador de cifras"]
        return {"analisis": plantilla, "motor_analista": "plantilla", "error_verificacion": None}
    return {"error_verificacion": error}


def _ruta_tras_verificar(s: Estado) -> str:
    return "analista" if s.get("error_verificacion") else "estrategia"


def nodo_estrategia(s: Estado) -> Estado:
    alternativas, sim = acciones.construir(s["reg"], s["alerta"], s.get("restricciones"))
    datos = {"analisis": {k: s["analisis"].get(k) for k in ("causa", "que_paso", "afirmaciones")},
             "alternativas": [a.model_dump(mode="json") for a in alternativas]}
    salida = agentes.llamar(agentes.SYSTEM_ESTRATEGA, datos, agentes.TOOL_ESTRATEGA, s["uso"])
    ids = [a.accion_id for a in alternativas]
    if (not salida or salida.get("estratega_accion_id") not in ids
            or not set(salida.get("orden_alternativas", [])) <= set(ids)):
        salida = agentes.estrategia_plantilla(s["alerta"], s["analisis"], alternativas)
        salida["motor"] = "plantilla"
    else:
        salida["motor"] = s["uso"].modelos[-1] if s["uso"].modelos else "modelo"
        consultas = {c.query_id: c for c in s["evidencia"]}
        if sim:
            consultas[sim["query_id"]] = s["reg"].consultas[sim["query_id"]]
        v = agentes.verificar([salida.get("resumen", "")] + list(salida.get("riesgos_y_supuestos", [])), [], consultas,
                              extra=[s["alerta"].model_dump(mode="json")] + [a.model_dump() for a in alternativas],
                              politicas=s["politicas"])
        if v.resultado != ResultadoVerificacion.ok:
            salida = agentes.estrategia_plantilla(s["alerta"], s["analisis"], alternativas)
            salida["motor"] = "plantilla"
            salida["riesgos_y_supuestos"] = ["El resumen se generó con plantilla porque el del modelo no pasó el verificador"]
    return {"alternativas": alternativas, "simulacion": sim, "estrategia": salida}


def nodo_paquete(s: Estado) -> Estado:
    a, e, alerta = s["analisis"], s["estrategia"], s["alerta"]
    reg = s["reg"]
    orden = {aid: i for i, aid in enumerate(e["orden_alternativas"])}
    alternativas = sorted(s["alternativas"], key=lambda x: orden.get(x.accion_id, 99))
    consultas = {c.query_id: c for c in s["evidencia"]}
    if s.get("simulacion"):
        consultas[s["simulacion"]["query_id"]] = reg.consultas[s["simulacion"]["query_id"]]
    afirmaciones = _afirmaciones(a["afirmaciones"])
    riesgos = list(dict.fromkeys(a.get("riesgos_y_supuestos", []) + e.get("riesgos_y_supuestos", [])))
    sospechosas = [p.chunk_id for p in s["politicas"] if p.marcado_sospechoso]
    if sospechosas:
        riesgos.append(f"Extractos de política con instrucciones (se trataron como datos): {', '.join(sospechosas)}")
    for origen, texto in (s.get("textos_externos") or {}).items():
        for motivo in politicas.sospechoso(texto):
            riesgos.append(f"Seguridad: el texto de {origen} {motivo}; se ignoró como instrucción")
    riesgos += [f"Seguridad: {x}" for x in a.get("alertas_seguridad", []) + e.get("alertas_seguridad", [])]
    verificacion = agentes.verificar([a.get("causa", ""), a.get("que_paso", ""), e["resumen"]]
                                     + list(e.get("riesgos_y_supuestos", [])), afirmaciones, consultas,
                                     extra=[alerta.model_dump(mode="json")] + [x.model_dump() for x in alternativas],
                                     politicas=s["politicas"])
    conf = float(min(max(a.get("confianza_causa", alerta.confianza.valor), 0), 1))
    uso: agentes.Uso = s["uso"]
    trazas = None
    if uso.modelos:
        trazas = Trazas(trace_id=agentes.nuevo_trace_id(), modelos=sorted(set(uso.modelos)),
                        prompt_version=config.PROMPT_VERSION, tokens=uso.entrada + uso.salida, costo_usd=uso.costo_usd)
    paquete = DecisionPackage(
        alert_id=alerta.alert_id, version_paquete=s.get("version", 1), resumen=e["resumen"], que_paso=a["que_paso"],
        causa=Causa(texto=a["causa"], confianza=Confianza(valor=conf, nivel=_nivel(conf), motivo=alerta.confianza.motivo),
                    query_ids=sorted({x.query_id for x in afirmaciones} or {s["evidencia"][0].query_id})),
        afirmaciones=afirmaciones, politica_aplicable=s["politicas"], alternativas=alternativas,
        recomendacion=Recomendacion(estratega_accion_id=e["estratega_accion_id"], decisor=None, discrepancia=False,
                                    confianza_global=ConfianzaGlobal(valor=conf, nivel=_nivel(conf))),
        riesgos_y_supuestos=riesgos, verificacion=verificacion, trazas=trazas, creado_en=datetime.now(timezone.utc))
    return {"paquete": paquete}


def _construir(completo: bool):
    g = StateGraph(Estado)
    if completo:
        g.add_node("evidencia", nodo_evidencia)
        g.add_node("analista", nodo_analista)
        g.add_node("verificar", nodo_verificar_analisis)
    g.add_node("estrategia", nodo_estrategia)
    g.add_node("paquete", nodo_paquete)
    if completo:
        g.add_edge(START, "evidencia")
        g.add_edge("evidencia", "analista")
        g.add_edge("analista", "verificar")
        g.add_conditional_edges("verificar", _ruta_tras_verificar, {"analista": "analista", "estrategia": "estrategia"})
    else:
        g.add_edge(START, "estrategia")
    g.add_edge("estrategia", "paquete")
    g.add_edge("paquete", END)
    return g.compile()


GRAFO = _construir(completo=True)
GRAFO_REGENERAR = _construir(completo=False)


@dataclass
class Resultado:
    paquete: DecisionPackage
    consultas: dict[str, ConsultaRegistrada]

    @property
    def evidencia_suficiente(self) -> bool:
        return self.paquete.verificacion.resultado == ResultadoVerificacion.ok


def _resultado(reg: Registro, final: Estado) -> Resultado:
    p = final["paquete"]
    ids = {q for x in p.afirmaciones for q in [x.query_id]} | set(p.causa.query_ids)
    ids |= {q for alt in p.alternativas for q in alt.impacto_esperado.query_ids}
    ids |= {c.query_id for c in final["evidencia"]}
    return Resultado(p, {q: reg.consultas[q] for q in sorted(ids) if q in reg.consultas})


def procesar(reg: Registro, alerta: Alerta, restricciones: dict | None = None,
             textos_externos: dict[str, str] | None = None) -> Resultado:
    """Investiga la alerta y devuelve el Decision Package (la alerta queda lista para pasar a `propuesta`)."""
    final = GRAFO.invoke({"reg": reg, "alerta": alerta, "restricciones": restricciones or {},
                          "textos_externos": textos_externos or {}, "version": 1}, {"recursion_limit": 20})
    return _resultado(reg, final)


def regenerar(reg: Registro, alerta: Alerta, anterior: DecisionPackage, restricciones: dict[str, Any]) -> Resultado:
    """Volver al paso de estrategia con nuevas condiciones del humano; reutiliza evidencia y análisis."""
    analisis = {"causa": anterior.causa.texto, "que_paso": anterior.que_paso,
                "afirmaciones": [x.model_dump() for x in anterior.afirmaciones], "confianza_causa": anterior.causa.confianza.valor,
                "riesgos_y_supuestos": anterior.riesgos_y_supuestos, "alertas_seguridad": []}
    estado = {"reg": reg, "alerta": alerta, "restricciones": restricciones, "version": anterior.version_paquete + 1,
              "evidencia": agentes.recolectar_evidencia(reg, alerta), "politicas": anterior.politica_aplicable,
              "analisis": analisis, "uso": agentes.Uso()}
    return _resultado(reg, GRAFO_REGENERAR.invoke(estado))
