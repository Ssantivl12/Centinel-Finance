"""Outcome Monitor: al avanzar el reloj revisa cada alerta ejecutada a 7, 30 y 60 días simulados de la ejecución.

Cartera: la alerta se resuelve si el cliente pagó al menos el 90% de lo que tenía vencido el día de la ejecución Y
el problema que la disparó ya no está (tendencia, tramo de más de 15 días, sobrecupo o concentración, según el tipo).
Pagar lo viejo mientras sigue atrasándose con lo nuevo no es resolver. A los 60 días, sin cumplir eso, queda sin
resolver. Cada revisión deja una etiqueta de resultado (pagó o no pagó) para aprendizaje.

Churn: mismo criterio sobre el snapshot al corte del horizonte. Se resuelve si el cliente volvió a comprar Y el detector
que abrió la alerta ya no dispara; un pedido aislado que no rompe la señal no resuelve. Una recompra no demuestra que la
acción la causó.
"""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import psycopg

from agentes.acciones import filas
from agentes.consultas import ejecutar
from contratos.alerta import Alerta, Metrica, TipoAlerta
from contratos.api import ResultadoSeguimiento, VerificacionResultado
from contratos.consulta import ConsultaRegistrada
from datos.churn import senales
from datos.clientes import decimal, evidencia, fecha
from vigia.cartera import ESTADO_CARTERA, TIPOS_CARTERA, UMBRALES as UMBRALES_CARTERA
from vigia.mora import consulta_deteccion, numero, pesos

HORIZONTES = (7, 30, 60)
UMBRAL_RECUPERADO_PCT = 90

Revision = tuple[VerificacionResultado, list[ConsultaRegistrada]]

RECUPERACION_MORA = """
WITH pagos AS (
  SELECT factura_id,
         coalesce(sum(valor) FILTER (WHERE fecha_pago <= %(ejecucion)s), 0) AS previo,
         sum(valor) AS actual
  FROM centinela.v_pagos WHERE fecha_pago <= %(corte)s GROUP BY factura_id),
saldos AS (
  SELECT f.valor_total - coalesce(p.previo, 0) AS inicial,
         greatest(0, f.valor_total - coalesce(p.actual, 0)) AS pendiente
  FROM centinela.v_facturas f LEFT JOIN pagos p USING (factura_id)
  WHERE f.cliente_id = %(cliente_id)s AND f.fecha_factura <= %(ejecucion)s
    AND f.fecha_vencimiento < %(ejecucion)s AND f.valor_total > coalesce(p.previo, 0)),
objetivo AS (
  SELECT inicial, greatest(0, inicial - pendiente) AS recuperado FROM saldos)
SELECT count(*) AS facturas_vencidas_al_ejecutar,
       count(*) FILTER (WHERE inicial = recuperado) AS facturas_pagadas,
       round(coalesce(sum(inicial), 0))::bigint AS monto_vencido_al_ejecutar_cop,
       round(coalesce(sum(recuperado), 0))::bigint AS monto_recuperado_cop,
       round(coalesce(100.0 * sum(recuperado) / nullif(sum(inicial), 0), 0), 1) AS pct_recuperado
FROM objetivo
"""


Problema = tuple[bool, str, list[Metrica], ConsultaRegistrada]


def _tendencia(conexion: psycopg.Connection, cliente_id: str, corte: date) -> Problema:
    deteccion = consulta_deteccion(conexion, cliente_id, corte)
    d = (filas(deteccion) or [{}])[0]
    if not d:
        return False, "el retraso ya no supera el umbral frente a su histórico", [], deteccion
    activo = bool(d["supera_umbral"])
    texto = (f"sigue pagando en {numero(d['mediana_dias_pago_reciente'])} días frente a "
             f"{numero(d['mediana_dias_pago_historica'])} de su histórico" if activo
             else "el retraso ya no supera el umbral frente a su histórico")
    return activo, texto, [Metrica(nombre="mediana_dias_pago", valor=d["mediana_dias_pago_reciente"],
                                   linea_base=d["mediana_dias_pago_historica"], unidad="días",
                                   umbral="aumento > 50% vs. histórico", query_id=deteccion.query_id)], deteccion


def _estado_cartera(conexion: psycopg.Connection, tipo: TipoAlerta, cliente_id: str, corte: date) -> Problema:
    estado = ejecutar(conexion, "estado_cartera", ESTADO_CARTERA, {"corte": corte, "cliente_id": cliente_id})
    e = (filas(estado) or [{}])[0]
    q = estado.query_id
    if tipo == TipoAlerta.sobrecupo:
        activo = bool(e) and e["saldo_abierto_cop"] > e["cupo_cop"]
        texto = (f"su saldo de {pesos(e['saldo_abierto_cop'])} sigue sobre el cupo de {pesos(e['cupo_cop'])}"
                 if activo else "su saldo ya está dentro del cupo")
        metricas = [Metrica(nombre="saldo_abierto", valor=e["saldo_abierto_cop"], linea_base=e["cupo_cop"],
                            unidad="COP", umbral="saldo > cupo", query_id=q)] if e else []
    elif tipo == TipoAlerta.concentracion_cartera:
        activo = bool(e) and (e["pct_vencido_total"] or 0) > UMBRALES_CARTERA.pct_concentracion
        texto = (f"concentra el {numero(e['pct_vencido_total'])}% de la cartera vencida" if activo
                 else "ya no concentra más del 10% de la cartera vencida")
        metricas = [Metrica(nombre="concentracion_cartera", valor=e["pct_vencido_total"] or 0, unidad="%",
                            umbral="> 10% del vencido total", query_id=q)] if e else []
    else:
        activo = bool(e) and (e["max_dias_vencido"] or 0) > UMBRALES_CARTERA.dias_vencido_alerta
        texto = (f"todavía tiene facturas con {e['max_dias_vencido']} días de vencidas" if activo
                 else "ya no tiene facturas con más de 15 días de vencidas")
        metricas = [Metrica(nombre="max_dias_vencido", valor=e["max_dias_vencido"], unidad="días",
                            umbral="> 15 días", query_id=q)] if e else []
    return activo, texto, metricas, estado


def revisar_cartera(conexion: psycopg.Connection, alerta: Alerta, ejecucion: date, horizonte: int) -> Revision:
    corte = ejecucion + timedelta(days=horizonte)
    cliente_id = alerta.entidad.entidad_id
    recuperacion = ejecutar(conexion, "recuperacion_mora", RECUPERACION_MORA,
                            {"cliente_id": cliente_id, "ejecucion": ejecucion, "corte": corte})
    activo, problema, metricas_problema, prueba = (
        _tendencia(conexion, cliente_id, corte) if alerta.tipo == TipoAlerta.mora_creciente
        else _estado_cartera(conexion, alerta.tipo, cliente_id, corte))
    r = filas(recuperacion)[0]
    pago = r["pct_recuperado"] >= UMBRAL_RECUPERADO_PCT
    resultado = _resultado(pago, activo, horizonte)

    metricas = [
        Metrica(nombre="pct_recuperado", valor=r["pct_recuperado"], unidad="%",
                umbral=f">= {UMBRAL_RECUPERADO_PCT}% de lo vencido al ejecutar", query_id=recuperacion.query_id),
        Metrica(nombre="monto_recuperado", valor=r["monto_recuperado_cop"], linea_base=r["monto_vencido_al_ejecutar_cop"],
                unidad="COP", query_id=recuperacion.query_id),
    ]
    metricas += metricas_problema
    seguimiento = VerificacionResultado(
        horizonte_dias=horizonte, fecha_ejecucion=ejecucion, fecha_revision=corte, resultado=resultado,
        etiqueta="pagó" if pago else "no pagó", problema_activo=activo,
        resumen=(f"A {horizonte} días de la ejecución recuperó {pesos(r['monto_recuperado_cop'])} de "
                 f"{pesos(r['monto_vencido_al_ejecutar_cop'])} vencidos ({numero(r['pct_recuperado'])}%) y {problema}."),
        metricas=metricas)
    return seguimiento, [recuperacion, prueba]


def _resultado(exito: bool, activo: bool, horizonte: int) -> ResultadoSeguimiento:
    if exito and not activo:
        return ResultadoSeguimiento.resuelta
    return ResultadoSeguimiento.sin_resolver if horizonte == HORIZONTES[-1] else ResultadoSeguimiento.en_curso


def revisar_recompra(snapshot, alerta: Alerta, ejecucion: date, horizonte: int) -> Revision:
    """El snapshot llega al corte del horizonte: solo ve pedidos hasta esa fecha."""
    corte = ejecucion + timedelta(days=horizonte)
    cliente_id = alerta.entidad.entidad_id
    lineas = [r for r in snapshot.lineas_cliente[cliente_id] if ejecucion < fecha(r["fecha"]) <= corte]
    dias = sorted({fecha(r["fecha"]) for r in snapshot.por_cliente[cliente_id] if ejecucion < fecha(r["fecha"]) <= corte})
    fila = {"recompro": bool(dias), "dias_hasta_recompra": (dias[0] - ejecucion).days if dias else None,
            "ventas_cop": round(sum(decimal(r["valor_neto"]) for r in lineas)),
            "margen_cop": round(sum(decimal(r["valor_neto"]) - decimal(r["cantidad"]) * decimal(r["costo_unitario"])
                                    for r in lineas))}
    recompra = evidencia("resultado_recompra", corte, [fila],
                         {"cliente_id": cliente_id, "inicio": str(ejecucion), "fin": str(corte)})
    if alerta.detector.detector_id == "deterioro_cliente":
        prueba = snapshot.consulta("senales_churn", cliente_id)
        activo = bool(senales(snapshot, cliente_id)["numero_senales"])
        problema = "sigue con señales de deterioro" if activo else "ya no muestra señales de deterioro"
    else:
        prueba = snapshot.consulta("actividad_cliente", cliente_id)
        activo = bool(snapshot.actividad(cliente_id)["incumple_regla_cadencia"])
        problema = "sigue fuera de su cadencia de compra" if activo else "volvió a su cadencia de compra"
    metricas = [
        Metrica(nombre="recompro", valor=float(fila["recompro"]), unidad="sí/no", query_id=recompra.query_id),
        Metrica(nombre="ventas_desde_ejecucion", valor=fila["ventas_cop"], unidad="COP", query_id=recompra.query_id),
        Metrica(nombre="margen_desde_ejecucion", valor=fila["margen_cop"], unidad="COP", query_id=recompra.query_id),
    ]
    compra = (f"volvió a comprar a los {fila['dias_hasta_recompra']} días ({pesos(fila['ventas_cop'])} en ventas)"
              if fila["recompro"] else "no volvió a comprar")
    seguimiento = VerificacionResultado(
        horizonte_dias=horizonte, fecha_ejecucion=ejecucion, fecha_revision=corte,
        resultado=_resultado(fila["recompro"], activo, horizonte),
        etiqueta="recompró" if fila["recompro"] else "no recompró", problema_activo=activo,
        resumen=f"A {horizonte} días de la ejecución {compra} y {problema}.", metricas=metricas)
    return seguimiento, [recompra, prueba]


VERIFICADORES_SNAPSHOT: dict[TipoAlerta, Callable[[Any, Alerta, date, int], Revision]] = {
    TipoAlerta.cliente_en_fuga: revisar_recompra,
}

VERIFICADORES: dict[TipoAlerta, Callable[[psycopg.Connection, Alerta, date, int], Revision]] = {
    tipo: revisar_cartera for tipo in TIPOS_CARTERA
}
