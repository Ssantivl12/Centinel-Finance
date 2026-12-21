import random
import time
from datetime import date, timedelta

import numpy as np

from agentes.riesgo_mora import Historial, agrupar, consultas_riesgo, evaluar, variables

CORTE = date(2026, 9, 30)


def _filas(semilla: int = 1) -> list[tuple]:
    """Un año de facturas: 40 clientes estables (algunos crónicamente tardíos) y C9999 que se deteriora desde junio."""
    azar = random.Random(semilla)
    filas = []
    for i in range(41):
        cliente = "C9999" if i == 40 else f"C{i:04d}"
        retraso_base = 20 if i % 8 == 0 else azar.uniform(-3, 5)
        emision = CORTE - timedelta(days=360)
        while emision <= CORTE:
            retraso = retraso_base + azar.gauss(0, 3)
            if cliente == "C9999" and emision >= date(2026, 6, 1):
                retraso = 35 + azar.gauss(0, 3)
            vencimiento = emision + timedelta(days=30)
            pago = vencimiento + timedelta(days=round(retraso))
            filas.append((cliente, 30, 50_000_000, emision, vencimiento, 1_000_000.0, pago if pago <= CORTE else None))
            emision += timedelta(days=5)
    return filas


def test_variables_solo_usan_lo_que_se_sabia_ese_dia():
    h = Historial(plazo=30, cupo=1_000_000, emision=np.array([0.0]), vencimiento=np.array([30.0]),
                  pago=np.array([50.0]), valor=np.array([500_000.0]))
    antes, despues = variables(h, np.array([40.0, 60.0]))
    assert antes[0] == 0
    assert antes[3] == 50 and antes[5] == 10
    assert despues[0] == 20 and despues[4] == 0


def test_el_cliente_que_se_deteriora_queda_primero():
    evaluacion = evaluar(agrupar(_filas()), CORTE)
    assert not isinstance(evaluacion, str)
    probabilidades = evaluacion.probabilidades
    assert max(probabilidades, key=probabilidades.get) == "C9999"
    assert probabilidades["C9999"] > 0.5
    assert evaluacion.auc_validacion is not None and evaluacion.auc_validacion > 0.8


def test_consultas_citables_con_probabilidad_puesto_y_factores():
    riesgo, factores = consultas_riesgo(evaluar(agrupar(_filas()), CORTE), "C9999", CORTE, time.perf_counter())
    fila = dict(zip(riesgo.columnas, riesgo.filas[0]))
    assert riesgo.nombre == "riesgo_mora_ml" and fila["puesto_riesgo"] == 1 and fila["clientes_evaluados"] == 41
    assert 50 < fila["probabilidad_mora_pct"] <= 100
    aportes = [abs(f[2]) for f in factores.filas]
    assert factores.nombre == "factores_riesgo_ml" and aportes == sorted(aportes, reverse=True)


def test_sin_datos_suficientes_no_hay_modelo_y_lo_dice():
    pocas = [f for f in _filas() if f[0] in ("C0001", "C0002")]
    evaluacion = evaluar(agrupar(pocas), CORTE)
    assert isinstance(evaluacion, str) and evaluacion.startswith("Sin modelo")
    (riesgo,) = consultas_riesgo(evaluacion, "C0001", CORTE, time.perf_counter())
    assert riesgo.columnas == ["cliente_id", "modelo", "motivo"] and riesgo.filas[0][1] == "sin_modelo"
