"""Evaluador de mora sobre el kit oficial en una base desechable; la base de la app no se toca."""
import os
from datetime import date
from pathlib import Path

import pytest

from herramientas.evaluar_mora import evaluar, sembrado

ADMIN = os.getenv('TEST_APP_ADMIN_URL')
KIT = Path(__file__).resolve().parents[2] / os.getenv('KIT_DIR', 'data/Kit_Equipos')


def test_sembrado_se_mide_solo_con_alertas_de_tendencia():
    evaluacion = {'replay': {'tendencias': [{'cliente': 'C2', 'creada': '2026-07-01'}, {'cliente': 'C1', 'creada': '2026-07-09'}],
                             'bandeja': [{'cliente': 'C1'}]}}
    resultado = sembrado(evaluacion, 'C1')
    assert resultado['tendencia_detectada'] and resultado['primera_alerta_tendencia'] == '2026-07-09'
    assert resultado['en_bandeja'] and resultado['otras_tendencias'] == [{'cliente': 'C2', 'creada': '2026-07-01'}]
    assert not sembrado(evaluacion, 'C9')['tendencia_detectada']


@pytest.mark.db
@pytest.mark.skipif(not ADMIN or not (KIT / 'datos/csv').is_dir(), reason='Falta TEST_APP_ADMIN_URL o el kit en KIT_DIR')
def test_replay_del_kit_oficial_coincide_con_el_kit_y_encuentra_a_c0496():
    resultado = evaluar(ADMIN, KIT, KIT / 'datos/csv', date(2026, 7, 1), date(2026, 7, 10))
    assert resultado['replay']['tendencias'] == [{'cliente': 'C0496', 'creada': '2026-07-09'}]
    contraste = resultado['contraste_kit']
    assert contraste['clientes_con_diferencias'] == 0 and contraste['clientes_con_saldo'] == 414
    assert contraste['vencido_total_cop']['centinela'] == contraste['vencido_total_cop']['kit']
