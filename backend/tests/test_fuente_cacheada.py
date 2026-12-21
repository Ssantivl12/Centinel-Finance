from datetime import date

from datos.clientes import FuenteCacheada

DIA, OTRO, TERCERO = date(2026, 9, 30), date(2026, 9, 29), date(2026, 9, 28)


def test_reutiliza_el_corte_hasta_refrescar_y_conserva_solo_los_ultimos(monkeypatch):
    lecturas = []
    fuente = FuenteCacheada(lambda corte: lecturas.append(corte) or object())
    primero = fuente(DIA)
    assert fuente(DIA) is primero and lecturas == [DIA]
    fuente.refrescar()
    assert fuente(DIA) is not primero and lecturas == [DIA, DIA]
    fuente(OTRO); fuente(DIA); fuente(TERCERO)
    fuente(DIA)
    fuente(OTRO)
    assert lecturas == [DIA, DIA, OTRO, TERCERO, OTRO]


def test_vence_tras_su_vigencia(monkeypatch):
    reloj = [0.0]
    monkeypatch.setattr('datos.clientes.time.monotonic', lambda: reloj[0])
    lecturas = []
    fuente = FuenteCacheada(lambda corte: lecturas.append(corte) or object())
    fuente(DIA)
    reloj[0] = FuenteCacheada.VIGENCIA_S - 1
    fuente(DIA)
    reloj[0] = FuenteCacheada.VIGENCIA_S * 2 + 1
    fuente(DIA)
    assert lecturas == [DIA, DIA]
