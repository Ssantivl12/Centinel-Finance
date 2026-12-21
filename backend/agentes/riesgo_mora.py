"""Riesgo de mora con ML, entregado como evidencia (spec 2026-10-02-mora-vigia-ml; plan, sección 13).

Regresión logística entrenada en cada análisis con los datos hasta el corte. Etiqueta débil de FIN-POL-004: la
factura terminó con más de 15 días de vencida. Las variables de cada ejemplo usan solo lo que se sabía el día de la
factura, así el modelo respeta el reloj simulado. No crea alertas ni cambia el orden de la Bandeja.
"""

import time
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
import psycopg
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler

from agentes.consultas import PAGOS_AL_CORTE, registrada
from contratos.consulta import ConsultaRegistrada

VERSION_VARIABLES = "mora-ml-2"
DIAS_ETIQUETA = 15
VENTANA_DIAS = 365
DIAS_VALIDACION = 60
MIN_EJEMPLOS = 200
MIN_POSITIVOS = 20

FACTORES = (
    "Días de retraso promedio de los pagos de los últimos 90 días",
    "Días de retraso promedio de los pagos de 90 a 365 días atrás",
    "Cambio del retraso reciente frente al previo, en días",
    "Saldo vencido como porcentaje del cupo",
    "Saldo abierto como porcentaje del cupo",
    "Días de vencida de la factura más atrasada",
    "Plazo de pago en días",
)

HISTORIAL_FACTURAS = PAGOS_AL_CORTE + """
SELECT f.cliente_id, c.plazo_dias, c.cupo_credito, f.fecha_factura, f.fecha_vencimiento, f.valor_total,
       CASE WHEN p.pagado >= f.valor_total THEN p.fecha_pago END, p.fechas, p.importes
FROM centinela.v_facturas f
JOIN centinela.v_clientes_credito c USING (cliente_id)
LEFT JOIN pagos p USING (factura_id)
WHERE f.fecha_factura <= %(corte)s AND f.fecha_factura > %(corte)s::date - 2 * %(ventana)s
ORDER BY f.cliente_id, f.fecha_factura
"""


@dataclass
class Historial:
    """Facturas de un cliente al corte, con fechas como ordinales; `pago` es infinito si seguía abierta."""
    plazo: float
    cupo: float
    emision: np.ndarray
    vencimiento: np.ndarray
    pago: np.ndarray
    valor: np.ndarray
    abonos: tuple = ()


@dataclass
class Evaluacion:
    modelo: Pipeline
    probabilidades: dict[str, float]
    variables: dict[str, np.ndarray]
    auc_validacion: float | None
    ejemplos: int
    positivos: int


def agrupar(filas: list[tuple]) -> dict[str, Historial]:
    """Filas de HISTORIAL_FACTURAS a un historial por cliente."""
    por_cliente: dict[str, list[tuple]] = {}
    for fila in filas:
        por_cliente.setdefault(fila[0], []).append(fila)
    historiales = {}
    for cliente_id, propias in por_cliente.items():
        historiales[cliente_id] = Historial(
            plazo=float(propias[0][1]), cupo=float(max(propias[0][2], 1)),
            emision=np.array([f[3].toordinal() for f in propias], dtype=float),
            vencimiento=np.array([f[4].toordinal() for f in propias], dtype=float),
            pago=np.array([f[6].toordinal() if f[6] else np.inf for f in propias], dtype=float),
            valor=np.array([float(f[5]) for f in propias]),
            abonos=tuple((i, fecha.toordinal(), float(valor))
                         for i, f in enumerate(propias) if len(f) > 7 and f[7]
                         for fecha, valor in zip(f[7], f[8]) if not f[6] or fecha < f[6]))
    return historiales


def variables(h: Historial, puntos: np.ndarray) -> np.ndarray:
    """Una fila por punto en el tiempo, en el orden de FACTORES, con solo lo que se sabía ese día."""
    t = puntos[:, None]
    pagada = h.pago <= t
    retraso = h.pago - h.vencimiento

    def promedio(mascara: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        n = mascara.sum(axis=1)
        suma = np.where(mascara, retraso, 0.0).sum(axis=1)
        return np.divide(suma, n, out=np.zeros(len(puntos)), where=n > 0), n > 0

    reciente, hay_reciente = promedio(pagada & (h.pago > t - 90))
    previo, hay_previo = promedio((h.pago <= t - 90) & (h.pago > t - VENTANA_DIAS))
    abierta = (h.emision < t) & ~pagada
    saldos = np.broadcast_to(h.valor, abierta.shape).copy()
    for indice, fecha, importe in h.abonos:
        saldos[puntos >= fecha, indice] -= importe
    abierta &= saldos > 0
    vencida = abierta & (h.vencimiento < t)
    return np.column_stack([
        reciente,
        previo,
        np.where(hay_reciente & hay_previo, reciente - previo, 0.0),
        100 * np.where(vencida, saldos, 0.0).sum(axis=1) / h.cupo,
        100 * np.where(abierta, saldos, 0.0).sum(axis=1) / h.cupo,
        np.where(vencida, t - h.vencimiento, 0.0).max(axis=1),
        np.full(len(puntos), h.plazo),
    ])


def ejemplos(h: Historial, corte: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Facturas cuya etiqueta ya se conoce al corte: variables al día de emisión, etiqueta y día de emisión."""
    conocida = (h.vencimiento <= corte - DIAS_ETIQUETA - 1) & (h.emision > corte - VENTANA_DIAS)
    emision = h.emision[conocida]
    etiqueta = (np.minimum(h.pago[conocida], corte) - h.vencimiento[conocida]) > DIAS_ETIQUETA
    return variables(h, emision), etiqueta.astype(int), emision


def _modelo() -> Pipeline:
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))


def evaluar(historiales: dict[str, Historial], corte: date) -> Evaluacion | str:
    """Entrena, valida en los últimos 60 días de ejemplos y puntúa a cada cliente al corte. Si no se puede, el motivo."""
    dia = corte.toordinal()
    partes = [ejemplos(h, dia) for h in historiales.values()]
    x = np.vstack([p[0] for p in partes]) if partes else np.empty((0, len(FACTORES)))
    y = np.concatenate([p[1] for p in partes]) if partes else np.empty(0, dtype=int)
    emision = np.concatenate([p[2] for p in partes]) if partes else np.empty(0)
    if len(y) < MIN_EJEMPLOS or y.sum() < MIN_POSITIVOS or y.sum() == len(y):
        return (f"Sin modelo: hay {len(y)} facturas con resultado conocido y {int(y.sum())} terminaron con más de "
                f"{DIAS_ETIQUETA} días de vencidas; se necesitan al menos {MIN_EJEMPLOS} y {MIN_POSITIVOS}.")

    auc = None
    limite = emision.max() - DIAS_VALIDACION
    entrena, valida = emision <= limite, emision > limite
    if len(set(y[entrena])) == 2 and len(set(y[valida])) == 2:
        modelo = _modelo().fit(x[entrena], y[entrena])
        auc = float(roc_auc_score(y[valida], modelo.predict_proba(x[valida])[:, 1]))

    modelo = _modelo().fit(x, y)
    al_corte = {c: variables(h, np.array([dia], dtype=float))[0] for c, h in historiales.items()}
    probabilidades = modelo.predict_proba(np.vstack(list(al_corte.values())))[:, 1]
    return Evaluacion(modelo=modelo, probabilidades=dict(zip(al_corte, map(float, probabilidades))),
                      variables=al_corte, auc_validacion=auc, ejemplos=len(y), positivos=int(y.sum()))


def aportes(evaluacion: Evaluacion, cliente_id: str) -> list[float]:
    """Aporte de cada variable al riesgo del cliente frente a un cliente promedio (log-odds; positivo lo sube)."""
    escala, regresion = evaluacion.modelo[0], evaluacion.modelo[-1]
    z = (evaluacion.variables[cliente_id] - escala.mean_) / escala.scale_
    return list(regresion.coef_[0] * z)


def consultas_riesgo(evaluacion: Evaluacion | str, cliente_id: str, corte: date,
                     inicio: float) -> list[ConsultaRegistrada]:
    parametros: dict[str, Any] = {"cliente_id": cliente_id, "corte": corte, "variables": VERSION_VARIABLES}
    huella = HISTORIAL_FACTURAS + VERSION_VARIABLES
    if isinstance(evaluacion, str) or cliente_id not in evaluacion.probabilidades:
        motivo = evaluacion if isinstance(evaluacion, str) else "Sin modelo: el cliente no tiene facturas en el último año."
        return [registrada("riesgo_mora_ml", huella, parametros, ["cliente_id", "modelo", "motivo"],
                           [[cliente_id, "sin_modelo", motivo]], inicio)]

    probabilidades = evaluacion.probabilidades
    puesto = 1 + sum(p > probabilidades[cliente_id] for p in probabilidades.values())
    auc = round(evaluacion.auc_validacion, 2) if evaluacion.auc_validacion is not None else None
    riesgo = registrada(
        "riesgo_mora_ml", huella, parametros,
        ["cliente_id", "modelo", "probabilidad_mora_pct", "puesto_riesgo", "clientes_evaluados",
         "auc_validacion", "facturas_entrenamiento", "facturas_con_mora", "etiqueta"],
        [[cliente_id, "regresion_logistica", round(100 * probabilidades[cliente_id], 1), puesto, len(probabilidades),
          auc, evaluacion.ejemplos, evaluacion.positivos,
          f"Próxima factura con más de {DIAS_ETIQUETA} días de vencida"]], inicio)
    valores = evaluacion.variables[cliente_id]
    filas = sorted(
        ([nombre, round(float(valor), 1), round(float(aporte), 2)]
         for nombre, valor, aporte in zip(FACTORES, valores, aportes(evaluacion, cliente_id))),
        key=lambda fila: -abs(fila[2]))
    factores = registrada("factores_riesgo_ml", huella, parametros, ["factor", "valor_cliente", "aporte_al_riesgo"],
                          filas, inicio)
    return [riesgo, factores]


def riesgo_mora(conexion: psycopg.Connection, cliente_id: str, corte: date) -> list[ConsultaRegistrada]:
    inicio = time.perf_counter()
    filas = conexion.execute(HISTORIAL_FACTURAS, {"corte": corte, "ventana": VENTANA_DIAS}).fetchall()
    return consultas_riesgo(evaluar(agrupar(filas), corte), cliente_id, corte, inicio)
