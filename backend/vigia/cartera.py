"""Detectores de cartera de FIN-POL-004 además de la tendencia de pago (spec 2026-10-02-mora-vigia-ml, sección 3c).

- Vencido por tramo (sección 4): al Digest cuando el cliente entra a un tramo de más de 15 días. El tramo de más de
  60 días con vencido material va a la Bandeja: la política manda bloquear despachos y escalar, es una decisión.
- Sobre cupo (sección 3): al Digest si además tiene facturas con más de 15 días de vencidas.
- Concentración (sección 5): más del 10% del vencido total con vencido material; se suma a la alerta de mora abierta
  del cliente o va a la Bandeja.

Un solo barrido por día para todos los clientes. La fila de cada cliente se registra como evidencia con su
cliente_id: el filtro solo actúa en el SELECT final, así que es el mismo resultado que ejecutarla para ese cliente.
"""

import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from functools import partial
from typing import Any

import psycopg

from agentes.acciones import tramo_mora
from agentes.consultas import registrada
from contratos.alerta import (
    Alerta, Bandeja, CambioEstado, Confianza, Detector, Entidad, EstadoAlerta, Impacto, Metrica, NivelConfianza,
    PoliticaRef, Severidad, TipoAlerta, TipoEntidad, TipoImpacto,
)
from contratos.cartera import ClienteCartera, ControlCartera, TramoCartera
from contratos.consulta import ConsultaRegistrada
from vigia.deteccion import Deteccion, Fusion
from vigia.mora import DETECCION_MORA, UMBRALES as UMBRALES_MORA, _parametros, numero, pesos

DETECTOR = Detector(detector_id="cartera_politica", detector_version="1.0")
TIPOS_CARTERA = (TipoAlerta.mora_creciente, TipoAlerta.cartera_vencida, TipoAlerta.sobrecupo,
                 TipoAlerta.concentracion_cartera)
TRAMOS_DIGEST = {"16_30": Severidad.baja, "31_60": Severidad.media, "mas_60": Severidad.alta}
NOMBRE_TRAMO = {"16_30": "16 a 30 días", "31_60": "31 a 60 días", "mas_60": "más de 60 días"}


@dataclass(frozen=True)
class UmbralesCartera:
    dias_vencido_alerta: int = 15
    pct_concentracion: float = 10
    monto_material_cop: int = 5_000_000


UMBRALES = UmbralesCartera()

ESTADO_CARTERA = """
WITH pagado AS (
  SELECT factura_id, sum(valor) AS pagado FROM centinela.v_pagos WHERE fecha_pago <= %(corte)s GROUP BY 1),
abiertas AS (
  SELECT f.cliente_id, f.fecha_vencimiento, f.valor_total - coalesce(p.pagado, 0) AS saldo
  FROM centinela.v_facturas f LEFT JOIN pagado p USING (factura_id)
  WHERE f.fecha_factura <= %(corte)s AND f.valor_total > coalesce(p.pagado, 0)),
por_cliente AS (
  SELECT cliente_id, sum(saldo) AS abierto,
         coalesce(sum(saldo) FILTER (WHERE fecha_vencimiento < %(corte)s), 0) AS vencido,
         max(%(corte)s::date - fecha_vencimiento) AS max_dias_vencido
  FROM abiertas GROUP BY 1)
SELECT c.cliente_id, c.segmento, c.plazo_dias, c.cupo_credito AS cupo_cop,
       round(pc.abierto)::bigint AS saldo_abierto_cop,
       round(pc.vencido)::bigint AS saldo_vencido_cop,
       pc.max_dias_vencido,
       round(100 * pc.vencido / nullif((SELECT sum(vencido) FROM por_cliente), 0), 1) AS pct_vencido_total
FROM centinela.v_clientes_credito c JOIN por_cliente pc USING (cliente_id)
WHERE %(cliente_id)s::text IS NULL OR c.cliente_id = %(cliente_id)s
ORDER BY pc.vencido DESC
"""


def _base(alert_id: str, corte: date, fila: dict[str, Any], consulta: ConsultaRegistrada) -> dict[str, Any]:
    ahora = datetime.now(timezone.utc)
    return {
        "alert_id": alert_id,
        "entidad": Entidad(tipo_entidad=TipoEntidad.cliente, entidad_id=fila["cliente_id"],
                           etiqueta=f"Cliente {fila['cliente_id']} · {fila['segmento']}"),
        "confianza": Confianza(valor=0.85, nivel=NivelConfianza.alta,
                               motivo="Saldos y días calculados de las facturas abiertas al corte"),
        "evidence_refs": [consulta.query_id],
        "detector": DETECTOR,
        "fecha_simulada": corte,
        "estado": EstadoAlerta.nueva,
        "historial_estados": [CambioEstado(estado=EstadoAlerta.nueva, actor="vigia", en=ahora)],
        "creada_en": ahora,
    }


def _max_dias(fila: dict[str, Any], consulta: ConsultaRegistrada) -> Metrica:
    return Metrica(nombre="max_dias_vencido", valor=fila["max_dias_vencido"], unidad="días",
                   umbral="tramos de 15, 30 y 60 días (FIN-POL-004 sección 4)", query_id=consulta.query_id)


def _concentracion(fila: dict[str, Any], consulta: ConsultaRegistrada) -> Metrica:
    return Metrica(nombre="concentracion_cartera", valor=fila["pct_vencido_total"], unidad="%",
                   umbral="> 10% del vencido total (FIN-POL-004 sección 5)", query_id=consulta.query_id)


def alerta_vencida(alert_id: str, corte: date, fila: dict[str, Any], tramo: str, consulta: ConsultaRegistrada,
                   clave_causa: str, bandeja: Bandeja) -> Alerta:
    return Alerta(
        **_base(alert_id, corte, fila, consulta),
        tipo=TipoAlerta.cartera_vencida, clave_causa=clave_causa,
        titulo=(f"{fila['cliente_id']} tiene {pesos(fila['saldo_vencido_cop'])} vencidos y su factura más "
                f"atrasada lleva {fila['max_dias_vencido']} días"),
        severidad=TRAMOS_DIGEST[tramo], bandeja=bandeja,
        impacto=Impacto(monto_cop=fila["saldo_vencido_cop"], tipo_impacto=TipoImpacto.en_riesgo,
                        formula_id="saldo_vencido", query_ids=[consulta.query_id]),
        metricas=[_max_dias(fila, consulta),
                  Metrica(nombre="saldo_vencido", valor=fila["saldo_vencido_cop"], unidad="COP",
                          umbral=f"tramo de {NOMBRE_TRAMO[tramo]}", query_id=consulta.query_id)],
        politica_refs=[PoliticaRef(codigo="FIN-POL-004", seccion="4")],
    )


def alerta_sobrecupo(alert_id: str, corte: date, fila: dict[str, Any], consulta: ConsultaRegistrada) -> Alerta:
    return Alerta(
        **_base(alert_id, corte, fila, consulta),
        tipo=TipoAlerta.sobrecupo, clave_causa=f"cliente:{fila['cliente_id']}",
        titulo=(f"{fila['cliente_id']} debe {pesos(fila['saldo_abierto_cop'])} con un cupo de "
                f"{pesos(fila['cupo_cop'])} y tiene facturas con {fila['max_dias_vencido']} días de vencidas"),
        severidad=Severidad.media, bandeja=Bandeja.digest,
        impacto=Impacto(monto_cop=fila["saldo_abierto_cop"] - fila["cupo_cop"], tipo_impacto=TipoImpacto.en_riesgo,
                        formula_id="exceso_sobre_cupo", query_ids=[consulta.query_id]),
        metricas=[Metrica(nombre="saldo_abierto", valor=fila["saldo_abierto_cop"], linea_base=fila["cupo_cop"],
                          unidad="COP", umbral="saldo > cupo (FIN-POL-004 sección 3)", query_id=consulta.query_id),
                  _max_dias(fila, consulta)],
        politica_refs=[PoliticaRef(codigo="FIN-POL-004", seccion="3")],
    )


def alerta_concentracion(alert_id: str, corte: date, fila: dict[str, Any], consulta: ConsultaRegistrada) -> Alerta:
    return Alerta(
        **_base(alert_id, corte, fila, consulta),
        tipo=TipoAlerta.concentracion_cartera, clave_causa=f"cliente:{fila['cliente_id']}",
        titulo=(f"{fila['cliente_id']} concentra el {numero(fila['pct_vencido_total'])}% de la "
                f"cartera vencida con {pesos(fila['saldo_vencido_cop'])}"),
        severidad=Severidad.critica, bandeja=Bandeja.bandeja,
        impacto=Impacto(monto_cop=fila["saldo_vencido_cop"], tipo_impacto=TipoImpacto.en_riesgo,
                        formula_id="saldo_vencido", query_ids=[consulta.query_id]),
        metricas=[_concentracion(fila, consulta), _max_dias(fila, consulta)],
        politica_refs=[PoliticaRef(codigo="FIN-POL-004", seccion="5")],
    )


def detectar_cartera(conexion: psycopg.Connection, corte: date, umbrales: UmbralesCartera = UMBRALES) -> list[Deteccion]:
    inicio = time.perf_counter()
    cursor = conexion.execute(ESTADO_CARTERA, {"corte": corte, "cliente_id": None})
    columnas = [d.name for d in cursor.description]
    detecciones = []
    for crudo in cursor.fetchall():
        fila = dict(zip(columnas, crudo))
        vencido = (fila["max_dias_vencido"] or 0) > umbrales.dias_vencido_alerta
        material = fila["saldo_vencido_cop"] >= umbrales.monto_material_cop
        concentra = (material and fila["pct_vencido_total"] is not None
                     and fila["pct_vencido_total"] > umbrales.pct_concentracion)
        sobre_cupo = vencido and fila["saldo_abierto_cop"] > fila["cupo_cop"]
        if not (vencido or concentra):
            continue
        consulta = registrada("estado_cartera", ESTADO_CARTERA, {"corte": corte, "cliente_id": fila["cliente_id"]},
                              columnas, [crudo], inicio)
        fila = dict(zip(consulta.columnas, consulta.filas[0]))
        cliente = f"cliente:{fila['cliente_id']}"
        cubierta = (TipoAlerta.mora_creciente, cliente)
        if vencido:
            tramo = tramo_mora(fila["max_dias_vencido"])
            escala = tramo == "mas_60" and material
            clave = f"{cliente}:tramo:{tramo}" + (":escalado" if escala else "")
            detecciones.append(Deteccion(
                tipo=TipoAlerta.cartera_vencida, clave_causa=clave, consultas=[consulta],
                armar=partial(alerta_vencida, corte=corte, fila=fila, tramo=tramo, consulta=consulta, clave_causa=clave,
                              bandeja=Bandeja.bandeja if escala else Bandeja.digest),
                suprimida_por=cubierta))
        if sobre_cupo:
            detecciones.append(Deteccion(
                tipo=TipoAlerta.sobrecupo, clave_causa=cliente, consultas=[consulta],
                armar=partial(alerta_sobrecupo, corte=corte, fila=fila, consulta=consulta), suprimida_por=cubierta))
        if concentra:
            detecciones.append(Deteccion(
                tipo=TipoAlerta.concentracion_cartera, clave_causa=cliente, consultas=[consulta],
                armar=partial(alerta_concentracion, corte=corte, fila=fila, consulta=consulta),
                fusion=Fusion(tipo=TipoAlerta.mora_creciente, clave_causa=cliente,
                              metricas=[_concentracion(fila, consulta)], severidad=Severidad.critica,
                              politica_refs=[PoliticaRef(codigo="FIN-POL-004", seccion="5")])))
    return detecciones


TRAMOS_CARTERA = """
WITH pagado AS (
  SELECT factura_id, sum(valor) AS pagado FROM centinela.v_pagos WHERE fecha_pago <= %(corte)s GROUP BY 1),
abiertas AS (
  SELECT f.cliente_id, %(corte)s::date - f.fecha_vencimiento AS dias, f.valor_total - coalesce(p.pagado, 0) AS saldo
  FROM centinela.v_facturas f LEFT JOIN pagado p USING (factura_id)
  WHERE f.fecha_factura <= %(corte)s AND f.valor_total > coalesce(p.pagado, 0))
SELECT CASE WHEN dias <= 0 THEN 'al_dia' WHEN dias <= 15 THEN '1_15' WHEN dias <= 30 THEN '16_30'
            WHEN dias <= 60 THEN '31_60' ELSE 'mas_60' END AS tramo,
       round(sum(saldo))::bigint AS saldo_cop, count(*) AS facturas, count(DISTINCT cliente_id) AS clientes
FROM abiertas GROUP BY 1
"""
ORDEN_TRAMOS = ("al_dia", "1_15", "16_30", "31_60", "mas_60")


def _filas(conexion: psycopg.Connection, consulta: str, parametros: dict[str, Any]) -> list[dict[str, Any]]:
    cursor = conexion.execute(consulta, parametros)
    columnas = [d.name for d in cursor.description]
    return [dict(zip(columnas, fila)) for fila in cursor.fetchall()]


def _decimal(valor: Any) -> float | None:
    return None if valor is None else float(valor)


def control_cartera(conexion: psycopg.Connection, corte: date, alertas: dict[str, list[str]],
                    umbrales: UmbralesCartera = UMBRALES) -> ControlCartera:
    """Foto de la cartera al corte con los mismos umbrales del Vigía; `alertas` son los expedientes por cliente."""
    estado = _filas(conexion, ESTADO_CARTERA, {"corte": corte, "cliente_id": None})
    tendencia = {f["cliente_id"]: f for f in _filas(conexion, DETECCION_MORA, _parametros(corte, None, UMBRALES_MORA))}
    tramos = {f["tramo"]: f for f in _filas(conexion, TRAMOS_CARTERA, {"corte": corte})}
    clientes = []
    for f in estado:
        t = tendencia.get(f["cliente_id"], {})
        cliente = ClienteCartera(
            cliente_id=f["cliente_id"], segmento=f["segmento"], saldo_abierto_cop=f["saldo_abierto_cop"],
            saldo_vencido_cop=f["saldo_vencido_cop"], max_dias_vencido=f["max_dias_vencido"],
            tramo=tramo_mora(f["max_dias_vencido"]) or "al_dia", cupo_cop=f["cupo_cop"],
            sobre_cupo=f["saldo_abierto_cop"] > f["cupo_cop"], pct_vencido_total=_decimal(f["pct_vencido_total"]),
            mediana_dias_pago_historica=_decimal(t.get("mediana_dias_pago_historica")),
            mediana_dias_pago_reciente=_decimal(t.get("mediana_dias_pago_reciente")),
            tendencia=bool(t.get("supera_umbral")), alert_ids=alertas.get(f["cliente_id"], []))
        dispara = ((cliente.max_dias_vencido or 0) > umbrales.dias_vencido_alerta or cliente.sobre_cupo or cliente.tendencia
                   or (cliente.pct_vencido_total or 0) > umbrales.pct_concentracion or cliente.alert_ids)
        if dispara:
            clientes.append(cliente)
    return ControlCartera(
        fecha_corte=corte, vencido_total_cop=sum(f["saldo_vencido_cop"] for f in estado),
        clientes_mas_15=sum((c.max_dias_vencido or 0) > umbrales.dias_vencido_alerta for c in clientes),
        clientes_sobre_cupo=sum(c.sobre_cupo for c in clientes),
        clientes_concentracion=sum((c.pct_vencido_total or 0) > umbrales.pct_concentracion for c in clientes),
        clientes_tendencia=sum(c.tendencia for c in clientes),
        tramos=[TramoCartera(tramo=n, saldo_cop=tramos[n]["saldo_cop"], facturas=tramos[n]["facturas"],
                             clientes=tramos[n]["clientes"]) if n in tramos
                else TramoCartera(tramo=n, saldo_cop=0, facturas=0, clientes=0) for n in ORDEN_TRAMOS],
        clientes=sorted(clientes, key=lambda c: -c.saldo_vencido_cop))
