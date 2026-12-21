from datetime import date, datetime, timezone

from agentes.verificador import cifras, permitidos_globales, verificar_analisis, verificar_textos
from contratos.consulta import ConsultaRegistrada


def _consulta(query_id, columnas, filas):
    return ConsultaRegistrada(query_id=query_id, nombre="prueba", parametros={"corte": "2026-09-30"},
                              fecha_corte=date(2026, 9, 30), columnas=columnas, filas=filas,
                              sql_hash="0" * 16, ejecutada_en=datetime.now(timezone.utc))


TENDENCIA = _consulta("Q-1", ["mes", "dias_pago_prom"], [["2025-12", 29.8], ["2026-07", 65.9]])
EXPOSICION = _consulta("Q-2", ["saldo_vencido_cop", "pct_vencido_total"], [[48647744, 14.1]])
CONSULTAS = {"Q-1": TENDENCIA, "Q-2": EXPOSICION}
POLITICA = ["31 a 60 días vencido, pedidos nuevos solo de contado. Más de 50% frente a su histórico."]


def _analisis(**cambios):
    base = {
        "que_paso": "Desde 2026 los días de pago subieron hasta 65,9 días.",
        "causa": {"texto": "Deterioro sostenido: de 29,8 a 65,9 días.", "confianza": "alta", "query_ids": ["Q-1"]},
        "afirmaciones": [{"texto": "Su vencido es el 14,1% del total.", "valores": [14.1], "query_id": "Q-2"}],
        "riesgos_y_supuestos": ["Supera el 50% de aumento que fija la política."],
    }
    base.update(cambios)
    return base


def test_lee_cifras_en_formato_colombiano():
    texto = "Pasó de 29,8 a 65,9 días y debe $ 48.647.744 (14,1%)."
    assert [v for _, v, _, _ in cifras(texto)] == [29.8, 65.9, 48647744.0, 14.1]


def test_ignora_codigos_de_entidades():
    assert cifras("C0496 compra en P0119@BOD-MDE") == []


def test_millones_y_redondeo_a_entero():
    permitidos = permitidos_globales(CONSULTAS, [])
    assert verificar_textos(["Debe 48,6 millones y paga a 66 días."], permitidos) == (2, [])


def test_cifra_inventada_no_pasa():
    permitidos = permitidos_globales(CONSULTAS, POLITICA)
    total, fallas = verificar_textos(["Paga un 121% más tarde."], permitidos)
    assert total == 0 and fallas == ["121%"]


def test_decimal_con_punto_no_pasa():
    total, fallas = verificar_textos(["Paga a 65.9 días."], permitidos_globales(CONSULTAS, []))
    assert fallas


def test_analisis_valido_pasa_con_cifras_de_consultas_y_politica():
    total, fallas = verificar_analisis(_analisis(), CONSULTAS, POLITICA)
    assert fallas == [] and total >= 5


def test_hallazgo_con_cifra_de_otra_consulta_falla():
    malo = _analisis(afirmaciones=[{"texto": "Paga a 65,9 días.", "valores": [65.9], "query_id": "Q-2"}])
    _, fallas = verificar_analisis(malo, CONSULTAS, POLITICA)
    assert any("Q-2" in f for f in fallas)


def test_cita_inexistente_falla():
    malo = _analisis(afirmaciones=[{"texto": "Algo.", "valores": [], "query_id": "Q-9"}])
    _, fallas = verificar_analisis(malo, CONSULTAS, POLITICA)
    assert any("Q-9" in f for f in fallas)


def test_sin_hallazgos_o_causa_sin_consultas_falla():
    _, fallas = verificar_analisis(_analisis(afirmaciones=[]), CONSULTAS, POLITICA)
    assert any("hallazgo" in f for f in fallas)
    sin_citas = _analisis(causa={"texto": "Sin datos.", "confianza": "baja", "query_ids": []})
    _, fallas = verificar_analisis(sin_citas, CONSULTAS, POLITICA)
    assert any("causa" in f for f in fallas)
