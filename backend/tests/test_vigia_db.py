import os
from datetime import date, timedelta

import psycopg
import pytest

from agentes.consultas import conectar
from vigia.cartera import detectar_cartera
from vigia.mora import detectar_mora
from vigia.resultados import revisar_cartera

URL = os.environ.get("DATABASE_URL")


def _disponible() -> bool:
    if not URL:
        return False
    try:
        with psycopg.connect(URL, connect_timeout=3):
            return True
    except psycopg.Error:
        return False


pytestmark = [pytest.mark.db, pytest.mark.skipif(not _disponible(), reason="Postgres con el kit no disponible")]


def _clientes(corte: date) -> list[str]:
    with conectar(URL) as conexion:
        return [d.clave_causa for d in detectar_mora(conexion, corte)]


def test_al_cierre_solo_detecta_a_c0496_con_alerta_trazable():
    with conectar(URL) as conexion:
        (deteccion,) = detectar_mora(conexion, date(2026, 9, 30))
    alerta = deteccion.armar("A-0100")
    assert alerta.clave_causa == "cliente:C0496" and alerta.severidad == "critica"
    assert alerta.impacto.monto_cop == 48_647_744
    referencias = {m.query_id for m in alerta.metricas} | set(alerta.impacto.query_ids)
    assert referencias <= {c.query_id for c in deteccion.consultas}


def test_antes_del_deterioro_visible_no_detecta_nada():
    assert _clientes(date(2026, 6, 30)) == []


def test_barrido_semanal_sin_falsos_positivos():
    corte, marcados = date(2025, 12, 1), {}
    while corte <= date(2026, 9, 30):
        for clave in _clientes(corte):
            marcados.setdefault(clave, corte)
        corte += timedelta(days=7)
    assert list(marcados) == ["cliente:C0496"]
    assert marcados["cliente:C0496"] <= date(2026, 7, 20)


def test_c0496_paga_lo_vencido_pero_sigue_atrasandose_y_queda_sin_resolver():
    with conectar(URL) as conexion:
        (deteccion,) = detectar_mora(conexion, date(2026, 7, 9))
        alerta = deteccion.armar("A-0100")
        revisiones = {h: revisar_cartera(conexion, alerta, date(2026, 7, 9), h)[0] for h in (7, 30, 60)}
    assert revisiones[7].resultado == "en_curso" and revisiones[7].etiqueta == "no pagó"
    pagado = revisiones[30]
    assert pagado.etiqueta == "pagó" and pagado.problema_activo and pagado.resultado == "en_curso"
    assert {m.nombre: m.valor for m in pagado.metricas}["monto_recuperado"] == 24_468_467
    assert revisiones[60].resultado == "sin_resolver"


def _por_tipo(corte: date) -> dict[str, list]:
    with conectar(URL) as conexion:
        detecciones = detectar_cartera(conexion, corte)
    agrupadas: dict[str, list] = {}
    for d in detecciones:
        agrupadas.setdefault(d.tipo, []).append(d)
    return agrupadas


def test_cartera_al_cierre_coincide_con_lo_verificado_de_c0496():
    detecciones = _por_tipo(date(2026, 9, 30))
    (concentracion,) = detecciones["concentracion_cartera"]
    fila = dict(zip(concentracion.consultas[0].columnas, concentracion.consultas[0].filas[0]))
    assert concentracion.clave_causa == "cliente:C0496" and concentracion.fusion is not None
    assert (fila["pct_vencido_total"], fila["saldo_vencido_cop"], fila["max_dias_vencido"]) == (14.1, 48_647_744, 34)


def test_tramos_y_sobrecupo_solo_con_mas_de_15_dias_vencido():
    detecciones = _por_tipo(date(2026, 7, 9))
    assert "concentracion_cartera" not in detecciones
    for d in detecciones["cartera_vencida"] + detecciones["sobrecupo"]:
        alerta = d.armar("A-0100")
        assert {m.nombre: m.valor for m in alerta.metricas}["max_dias_vencido"] > 15
        escalada = d.clave_causa.endswith(":escalado")
        assert alerta.bandeja == ("bandeja" if escalada else "digest")
        assert d.suprimida_por == ("mora_creciente", d.clave_causa.split(":tramo")[0])
    assert all(d.armar("A-0100").impacto.monto_cop > 0 for d in detecciones["sobrecupo"])


def test_seguimiento_de_un_caso_de_digest():
    with conectar(URL) as conexion:
        deteccion = next(d for d in detectar_cartera(conexion, date(2026, 7, 9)) if d.tipo == "cartera_vencida")
        seguimiento, consultas = revisar_cartera(conexion, deteccion.armar("A-0100"), date(2026, 7, 9), 60)
    assert seguimiento.resultado in ("resuelta", "sin_resolver")
    assert {m.query_id for m in seguimiento.metricas} <= {c.query_id for c in consultas}


def test_concentracion_exige_vencido_material():
    assert "concentracion_cartera" not in _por_tipo(date(2025, 11, 1))
    (concentracion,) = _por_tipo(date(2025, 12, 11))["concentracion_cartera"]
    assert concentracion.clave_causa == "cliente:C0416" and concentracion.armar("A-0100").impacto.monto_cop >= 5_000_000


def test_mas_de_60_dias_material_escala_a_la_bandeja():
    detecciones = _por_tipo(date(2026, 2, 21))["cartera_vencida"]
    alertas = {d.clave_causa: d.armar("A-0100") for d in detecciones}
    escalada = alertas["cliente:C0406:tramo:mas_60:escalado"]
    assert escalada.bandeja == "bandeja" and escalada.severidad == "alta" and escalada.impacto.monto_cop == 22_920_580
    pequenas = [a for c, a in alertas.items() if c.endswith(":tramo:mas_60")]
    assert pequenas and all(a.bandeja == "digest" and a.impacto.monto_cop < 5_000_000 for a in pequenas)


def test_control_de_cartera_cuadra_con_el_vigia_y_enlaza_expedientes():
    from vigia.cartera import control_cartera
    with conectar(URL) as conexion:
        control = control_cartera(conexion, date(2026, 9, 30), {"C0496": ["A-0001"]})
    vencidos = sum(t.saldo_cop for t in control.tramos if t.tramo != "al_dia")
    assert control.vencido_total_cop == vencidos
    c0496 = next(c for c in control.clientes if c.cliente_id == "C0496")
    assert c0496.tendencia and c0496.alert_ids == ["A-0001"] and c0496.tramo == "31_60"
    assert (c0496.saldo_vencido_cop, c0496.pct_vencido_total) == (48_647_744, 14.1)
    assert control.clientes_tendencia == 1 and control.clientes_concentracion == 1
    assert [c.saldo_vencido_cop for c in control.clientes] == sorted((c.saldo_vencido_cop for c in control.clientes), reverse=True)
