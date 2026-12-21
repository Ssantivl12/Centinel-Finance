"""Detector de mora creciente (FIN-POL-004 sección 5; spec 2026-10-02-mora-vigia-ml).

Compara la mediana de días de pago de las facturas recientes "maduras" con la del histórico del cliente. Una factura
reciente es madura si ya pasaron 1,5 veces los días de pago habituales desde su emisión: si sigue abierta, sus días
transcurridos ya superan el umbral y cuentan como cota inferior. Así se evita el sesgo de supervivencia (trampa 3
del plan): las facturas recientes de un cliente lento todavía no están pagadas.
"""

from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from functools import partial

import psycopg

from agentes.acciones import filas
from agentes.consultas import EXPOSICION_CLIENTE, PAGOS_AL_CORTE, ejecutar
from contratos.alerta import (
    Alerta, Bandeja, CambioEstado, Confianza, Detector, Entidad, EstadoAlerta, Impacto, Metrica, NivelConfianza,
    PoliticaRef, Severidad, TipoAlerta, TipoEntidad, TipoImpacto,
)
from contratos.consulta import ConsultaRegistrada
from vigia.deteccion import Deteccion

DETECTOR = Detector(detector_id="mora_tendencia", detector_version="1.1")


@dataclass(frozen=True)
class UmbralesMora:
    factor_aumento: float = 1.5
    base_desde_dias: int = 365
    base_hasta_dias: int = 120
    ventana_reciente_dias: int = 30
    min_facturas_base: int = 5
    min_facturas_recientes: int = 4
    critica_max_dias_vencido: int = 60
    critica_pct_vencido_total: float = 10


UMBRALES = UmbralesMora()

DETECCION_MORA = PAGOS_AL_CORTE + """,
f AS (
  SELECT f.cliente_id, f.fecha_factura, coalesce(p.pagado, 0) < f.valor_total AS abierta,
         (CASE WHEN p.pagado >= f.valor_total THEN p.fecha_pago ELSE %(corte)s::date END) - f.fecha_factura AS dias
  FROM centinela.v_facturas f LEFT JOIN pagos p USING (factura_id)
  WHERE f.fecha_factura <= %(corte)s AND (%(cliente_id)s::text IS NULL OR f.cliente_id = %(cliente_id)s)),
base AS (
  SELECT cliente_id, percentile_cont(0.5) WITHIN GROUP (ORDER BY dias) AS mediana, count(*) AS facturas
  FROM f
  WHERE NOT abierta AND fecha_factura BETWEEN %(corte)s::date - %(base_desde_dias)s AND %(corte)s::date - %(base_hasta_dias)s
  GROUP BY 1),
reciente AS (
  SELECT f.cliente_id, percentile_cont(0.5) WITHIN GROUP (ORDER BY f.dias) AS mediana, count(*) AS facturas,
         count(*) FILTER (WHERE f.abierta) AS abiertas
  FROM f JOIN base b USING (cliente_id)
  WHERE f.fecha_factura <= %(corte)s::date - ceil(%(factor_aumento)s * b.mediana)::int
    AND f.fecha_factura > %(corte)s::date - ceil(%(factor_aumento)s * b.mediana)::int - %(ventana_reciente_dias)s
  GROUP BY 1)
SELECT b.cliente_id,
       round(b.mediana::numeric, 1) AS mediana_dias_pago_historica,
       b.facturas AS facturas_historicas,
       round(r.mediana::numeric, 1) AS mediana_dias_pago_reciente,
       r.facturas AS facturas_recientes,
       r.abiertas AS facturas_recientes_abiertas,
       round((100 * (r.mediana / nullif(b.mediana, 0) - 1))::numeric, 1) AS aumento_pct,
       (b.facturas >= %(min_facturas_base)s AND r.facturas >= %(min_facturas_recientes)s
        AND r.mediana > %(factor_aumento)s * b.mediana) AS supera_umbral
FROM base b JOIN reciente r USING (cliente_id)
ORDER BY aumento_pct DESC
"""


def _parametros(corte: date, cliente_id: str | None, umbrales: UmbralesMora) -> dict:
    campos = asdict(umbrales)
    return {"corte": corte, "cliente_id": cliente_id,
            **{k: campos[k] for k in ("factor_aumento", "base_desde_dias", "base_hasta_dias", "ventana_reciente_dias",
                                      "min_facturas_base", "min_facturas_recientes")}}


def consulta_deteccion(conexion: psycopg.Connection, cliente_id: str, corte: date,
                       umbrales: UmbralesMora = UMBRALES) -> ConsultaRegistrada:
    """La detección de un cliente como consulta registrada: la cita la alerta y la recibe el Analista."""
    return ejecutar(conexion, "deteccion_mora", DETECCION_MORA, _parametros(corte, cliente_id, umbrales))


def numero(valor: float) -> str:
    return str(int(valor)) if valor == int(valor) else f"{valor:.1f}".replace(".", ",")


def pesos(monto: int) -> str:
    return "$ " + f"{monto:,}".replace(",", ".")


def alerta_mora(alert_id: str, corte: date, deteccion: ConsultaRegistrada, exposicion: ConsultaRegistrada,
                umbrales: UmbralesMora = UMBRALES) -> Alerta:
    """Arma la alerta con plantilla: cada cifra sale de una de las dos consultas citadas."""
    d, e = filas(deteccion)[0], filas(exposicion)[0]
    critica = (e["max_dias_vencido"] > umbrales.critica_max_dias_vencido
               or (e["pct_vencido_total"] or 0) > umbrales.critica_pct_vencido_total)
    alta_confianza = d["facturas_recientes"] >= 2 * umbrales.min_facturas_recientes
    ahora = datetime.now(timezone.utc)
    return Alerta(
        alert_id=alert_id,
        tipo=TipoAlerta.mora_creciente,
        entidad=Entidad(tipo_entidad=TipoEntidad.cliente, entidad_id=d["cliente_id"],
                        etiqueta=f"Cliente {d['cliente_id']} · {e['segmento']}"),
        clave_causa=f"cliente:{d['cliente_id']}",
        titulo=(f"{d['cliente_id']} pasó de pagar en {numero(d['mediana_dias_pago_historica'])} a "
                f"{numero(d['mediana_dias_pago_reciente'])} días y tiene {pesos(e['saldo_vencido_cop'])} vencidos"),
        severidad=Severidad.critica if critica else Severidad.alta,
        bandeja=Bandeja.bandeja,
        impacto=Impacto(monto_cop=e["saldo_vencido_cop"], tipo_impacto=TipoImpacto.en_riesgo, formula_id="saldo_vencido",
                        query_ids=[exposicion.query_id]),
        confianza=Confianza(
            valor=0.85 if alta_confianza else 0.6,
            nivel=NivelConfianza.alta if alta_confianza else NivelConfianza.media,
            motivo=(f"Mediana de {d['facturas_recientes']} facturas recientes frente a "
                    f"{d['facturas_historicas']} de su histórico")),
        metricas=[
            Metrica(nombre="mediana_dias_pago", valor=d["mediana_dias_pago_reciente"],
                    linea_base=d["mediana_dias_pago_historica"], unidad="días",
                    umbral="aumento > 50% vs. histórico", query_id=deteccion.query_id),
            Metrica(nombre="pct_vencido_total", valor=e["pct_vencido_total"] or 0, unidad="%",
                    umbral="> 10% del vencido total", query_id=exposicion.query_id),
            Metrica(nombre="saldo_abierto", valor=e["saldo_abierto_cop"], linea_base=e["cupo_cop"], unidad="COP",
                    umbral="saldo > cupo", query_id=exposicion.query_id),
            Metrica(nombre="max_dias_vencido", valor=e["max_dias_vencido"], unidad="días",
                    umbral="tramos de 15, 30 y 60 días", query_id=exposicion.query_id),
        ],
        evidence_refs=[deteccion.query_id, exposicion.query_id],
        politica_refs=[PoliticaRef(codigo="FIN-POL-004", seccion="5"), PoliticaRef(codigo="FIN-POL-004", seccion="4")],
        detector=DETECTOR,
        fecha_simulada=corte,
        estado=EstadoAlerta.nueva,
        historial_estados=[CambioEstado(estado=EstadoAlerta.nueva, actor="vigia", en=ahora)],
        creada_en=ahora,
    )


def detectar_mora(conexion: psycopg.Connection, corte: date, umbrales: UmbralesMora = UMBRALES) -> list[Deteccion]:
    cursor = conexion.execute(DETECCION_MORA, _parametros(corte, None, umbrales))
    marcados = [fila[0] for fila in cursor.fetchall() if fila[-1]]
    detecciones = []
    for cliente_id in marcados:
        deteccion = consulta_deteccion(conexion, cliente_id, corte, umbrales)
        exposicion = ejecutar(conexion, "exposicion_cliente", EXPOSICION_CLIENTE, {"cliente_id": cliente_id, "corte": corte})
        if not exposicion.filas:
            continue
        detecciones.append(Deteccion(
            tipo=TipoAlerta.mora_creciente, clave_causa=f"cliente:{cliente_id}", consultas=[deteccion, exposicion],
            armar=partial(alerta_mora, corte=corte, deteccion=deteccion, exposicion=exposicion, umbrales=umbrales)))
    return detecciones
