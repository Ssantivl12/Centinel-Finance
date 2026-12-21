"""Dobles de prueba compartidos: un Claude guionado y respuestas válidas para la alerta A-0001."""

from typing import Any

from agentes.modelos import Respuesta


class ClaudeFalso:
    """Responde por nombre de esquema según un guion; nunca usa la red."""

    def __init__(self, guion: dict[str, list[Any]]) -> None:
        self.guion = {nombre: list(respuestas) for nombre, respuestas in guion.items()}
        self.llamadas: list[dict[str, Any]] = []

    def estructurado(self, *, modelo, sistema, mensajes, esquema, max_tokens=16000):
        self.llamadas.append({"modelo": modelo, "esquema": esquema.__name__, "sistema": sistema,
                              "mensajes": [dict(m) for m in mensajes]})
        siguiente = self.guion[esquema.__name__].pop(0)
        if isinstance(siguiente, Exception):
            raise siguiente
        return Respuesta(datos=esquema.model_validate(siguiente), modelo=modelo,
                         tokens_entrada=1000, tokens_salida=200, costo_usd=0.004)


def analisis_ok() -> dict[str, Any]:
    return {
        "que_paso": "Desde abril de 2026 los días de pago subieron mes a mes hasta 65,9 días.",
        "causa": {"texto": "Deterioro sostenido del pago: de 29,8 días en diciembre a 65,9 en julio.",
                  "confianza": "alta", "query_ids": ["Q-0001"]},
        "afirmaciones": [
            {"texto": "En julio pagó en promedio a 65,9 días.", "valores": [65.9], "query_id": "Q-0001",
             "referencias": [{"columna": "dias_pago_prom", "fila": 9, "valor": 65.9, "unidad": "días",
                              "entidad": "C0496", "fecha_corte": "2026-09-30"}]},
            {"texto": "Su saldo vencido es el 14,1% del vencido total.", "valores": [14.1], "query_id": "Q-0003",
             "referencias": [{"columna": "pct_vencido_total", "fila": 0, "valor": 14.1, "unidad": "%",
                              "entidad": "C0496", "fecha_corte": "2026-09-30"}]},
        ],
        "riesgos_y_supuestos": ["Agosto y septiembre aún tienen facturas sin pagar."],
    }


def analisis_inventado() -> dict[str, Any]:
    analisis = analisis_ok()
    analisis["afirmaciones"] = [{"texto": "Hoy paga un 121% más tarde que antes.", "valores": [121.0], "query_id": "Q-0001"}]
    return analisis


def redaccion_ok(accion: str = "pedidos_solo_contado") -> dict[str, Any]:
    return {"accion_recomendada": accion,
            "resumen": "C0496 paga cada vez más tarde y tiene $ 13.929.947 en el tramo de 31 a 60 días.",
            "riesgos": ["Pasar a contado puede reducir sus compras."]}


def decisor_ok(accion: str = "pedidos_solo_contado", probabilidad: float = 0.82) -> dict[str, Any]:
    return {"accion_id": accion, "probabilidad_accion": probabilidad, "cumple_politica": True,
            "probabilidad_cumple": 0.9, "evidencia_suficiente": True, "probabilidad_evidencia": 0.85,
            "urgencia": "alta", "extractos_con_instrucciones": []}


def guion_ok() -> dict[str, list[Any]]:
    return {"AnalisisLLM": [analisis_ok()], "RedaccionEstratega": [redaccion_ok()], "RespuestaDecisor": [decisor_ok()]}
