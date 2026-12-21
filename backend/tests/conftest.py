import json
import os
from pathlib import Path

import pytest

os.environ['CENTINELA_ENV_FILE'] = ''
for variable in ('OPENAI_API_KEY', 'ANTHROPIC_API_KEY', 'TYPESAFE_API_KEY', 'CENTINELA_IA', 'CENTINELA_GPT_MODEL'):
    os.environ.pop(variable, None)

from contratos.alerta import EstadoAlerta
from contratos.paquete import DecisionPackage
from plataforma import app as aplicacion
from plataforma.app import almacen

PAQUETE_A0001 = Path(__file__).parent / "datos" / "paquete_a0001.json"


@pytest.fixture(autouse=True)
def _estado_limpio(monkeypatch):
    monkeypatch.setattr(aplicacion, "vigia", None)
    monkeypatch.setattr(aplicacion, "monitor", None)
    monkeypatch.setattr(aplicacion, "orquestador", None)
    almacen.reiniciar(None)


@pytest.fixture
def propuesta_a0001():
    """A-0001 en estado propuesta con el Decision Package de ejemplo, como si lo hubiera armado el orquestador."""
    almacen.paquetes["A-0001"] = DecisionPackage.model_validate(json.loads(PAQUETE_A0001.read_text(encoding="utf-8")))
    almacen.cambiar_estado("A-0001", EstadoAlerta.en_analisis, "prueba")
    almacen.cambiar_estado("A-0001", EstadoAlerta.propuesta, "prueba")
    return almacen.alertas["A-0001"]
