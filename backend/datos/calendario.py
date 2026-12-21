"""Días hábiles en Colombia para plazos de política (lunes a viernes sin festivos nacionales).

Los festivos se calculan con la Ley 51 de 1983 (traslado a lunes) y la fecha de Pascua; no se incluyen
festivos regionales ni días compensatorios que la empresa pueda definir.
"""
from datetime import date, timedelta
from functools import cache

FIJOS = ((1, 1), (5, 1), (7, 20), (8, 7), (12, 8), (12, 25))
TRASLADABLES = ((1, 6), (3, 19), (6, 29), (8, 15), (10, 12), (11, 1), (11, 11))
DESDE_PASCUA = (-3, -2, 43, 64, 71)


def pascua(anio: int) -> date:
    """Domingo de Pascua del calendario gregoriano (algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = anio % 19, anio // 100, anio % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = (h + l - 7 * m + 114) % 31 + 1
    return date(anio, mes, dia)


def _lunes_siguiente(d: date) -> date:
    return d + timedelta(days=(7 - d.weekday()) % 7)


@cache
def festivos(anio: int) -> frozenset[date]:
    p = pascua(anio)
    return frozenset([*(date(anio, m, d) for m, d in FIJOS),
                      *(_lunes_siguiente(date(anio, m, d)) for m, d in TRASLADABLES),
                      *(p + timedelta(days=n) for n in DESDE_PASCUA)])


def es_habil(d: date) -> bool:
    return d.weekday() < 5 and d not in festivos(d.year)


def sumar_dias_habiles(desde: date, dias: int) -> date:
    """Fecha en que vence un plazo de `dias` hábiles contados desde el día siguiente a `desde`."""
    actual, contados = desde, 0
    while contados < dias:
        actual += timedelta(days=1)
        contados += es_habil(actual)
    return actual


def dias_habiles_entre(desde: date, hasta: date) -> int:
    """Días hábiles d con desde < d <= hasta; cero si `hasta` no es posterior."""
    return sum(es_habil(desde + timedelta(days=n)) for n in range(1, (hasta - desde).days + 1))
