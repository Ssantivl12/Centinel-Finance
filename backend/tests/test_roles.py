from datetime import datetime, timezone

import pydantic
import pytest

from agentes import roles
from agentes.escenarios import ESCENARIOS
from contratos.alerta import TipoAlerta
from contratos.paquete import RechazoPrevio
from plataforma.app import almacen

ESCENARIO = ESCENARIOS[TipoAlerta.mora_creciente]


def _consultas():
    return [almacen.consultas[q] for q in ("Q-0001", "Q-0002", "Q-0003")]


def test_prompt_del_analista_delimita_evidencia_politica_y_rechazos():
    rechazo = RechazoPrevio(alert_id="A-0001", motivo="Ya existe un acuerdo de pago",
                            decidido_en=datetime(2026, 9, 1, tzinfo=timezone.utc))
    prompt = roles.prompt_analista(almacen.alertas["A-0001"], ESCENARIO, _consultas(), [rechazo])
    assert '<consulta query_id="Q-0001"' in prompt and "</consulta>" in prompt
    assert '<politica chunk_id="FIN-POL-004-SEG-31-60">' in prompt
    assert "<rechazo>Ya existe un acuerdo de pago</rechazo>" in prompt


def test_esquema_de_redaccion_solo_admite_acciones_permitidas():
    esquema = roles.esquema_redaccion(["pedidos_solo_contado", "llamada_acuerdo_pago"])
    assert esquema.__name__ == "RedaccionEstratega"
    with pytest.raises(pydantic.ValidationError):
        esquema.model_validate({"accion_recomendada": "bloquear_todo", "resumen": "x", "riesgos": []})


def test_reintento_agrega_al_final_sin_editar_lo_anterior():
    originales = [{"role": "user", "content": "evidencia"}]
    nuevos = roles.con_reintento(originales, {"resumen": "x"}, ["«121%» no aparece"])
    assert originales == [{"role": "user", "content": "evidencia"}]
    assert [m["role"] for m in nuevos] == ["user", "assistant", "user"]
    assert "121%" in nuevos[-1]["content"]


def test_sin_acciones_combinables_el_esquema_no_ofrece_planes():
    sin_pasos = roles.esquema_redaccion(["pedidos_solo_contado", "revisar_cupo"], [])
    assert "planes" not in sin_pasos.model_fields
    con_pasos = roles.esquema_redaccion(["contacto", "oferta"], ["contacto"])
    assert "planes" in con_pasos.model_fields
    with pytest.raises(pydantic.ValidationError):
        con_pasos.model_validate({"accion_recomendada": "oferta", "resumen": "x", "riesgos": [],
                                  "planes": [{"acciones": ["oferta"]}]})
