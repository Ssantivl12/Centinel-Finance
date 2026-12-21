"""Adaptador de Responses. La API recibe esquemas y evidencia, nunca funciones de escritura."""
import json
import os
import re
from types import SimpleNamespace

import openai
from pydantic import ValidationError

from agentes.errores import FalloAgente
from agentes.modelos import Respuesta

MODELO = "gpt-5.4-mini"


def formato(esquema):
    """Convertir los esquemas cerrados de los roles al subconjunto estricto."""
    def cerrar(nodo):
        if isinstance(nodo, list):
            for hijo in nodo:
                cerrar(hijo)
        elif isinstance(nodo, dict):
            nodo.pop("default", None)
            if "const" in nodo:
                nodo["enum"] = [nodo.pop("const")]
            if nodo.get("type") == "object":
                nodo["additionalProperties"] = False
                nodo["required"] = list(nodo.get("properties", {}))
            for hijo in nodo.values():
                cerrar(hijo)
    schema = esquema.model_json_schema()
    cerrar(schema)
    return {"type": "json_schema", "name": esquema.__name__, "schema": schema, "strict": True}


def historial(mensajes):
    for m in mensajes:
        if isinstance(m["content"], str):
            yield m
        elif m["role"] == "assistant":
            for b in m["content"]:
                if b.type == "tool_use":
                    yield {"type": "function_call", "name": b.name, "call_id": b.id, "arguments": b.arguments}
                else:
                    yield {"role": "assistant", "content": b.text}
        else:
            for b in m["content"]:
                yield {"type": "function_call_output", "call_id": b["tool_use_id"], "output": b["content"]}


class ClienteGPT:
    proveedor = "openai"

    def __init__(self, cliente=None, registrar_uso=None):
        self.cliente = cliente or openai.OpenAI(max_retries=2, timeout=120.0)
        self.registrar_uso = registrar_uso
        self.modelo = os.getenv("CENTINELA_GPT_MODEL") or MODELO

    def con_registro(self, registrar_uso):
        return ClienteGPT(self.cliente, registrar_uso)

    def _solicitar(self, sistema, mensajes, max_tokens, **opciones):
        try:
            r = self.cliente.responses.create(model=self.modelo, instructions=sistema,
                input=list(historial(mensajes)), max_output_tokens=max_tokens, store=False,
                reasoning={"effort": "none"}, **opciones)
        except openai.APIError as exc:
            raise FalloAgente("modelo_no_disponible",
                              f"OpenAI no disponible ({getattr(exc, 'status_code', None) or 'conexión'})") from exc
        entrada = r.usage.input_tokens if r.usage else 0
        salida = r.usage.output_tokens if r.usage else 0
        cache = (getattr(r.usage.input_tokens_details, "cached_tokens", 0) or 0) if r.usage else 0
        costo = None
        if r.usage and re.sub(r"-\d{4}-\d{2}-\d{2}$", "", r.model) == MODELO:
            costo = round(((entrada-cache)*0.75 + cache*0.075 + salida*4.50)/1_000_000, 9)
        if self.registrar_uso:
            self.registrar_uso(dict(proveedor=self.proveedor, modelo=r.model, tokens_entrada=entrada,
                                    tokens_salida=salida, costo_usd=costo))
        if r.status != "completed":
            raise FalloAgente("respuesta_invalida", "Respuesta incompleta de OpenAI")
        if any(b.type == "refusal" for item in r.output if item.type == "message" for b in item.content):
            raise FalloAgente("rechazo_del_modelo", "El modelo declinó la solicitud")
        return r, entrada, salida, costo

    def estructurado(self, *, modelo, sistema, mensajes, esquema, max_tokens=16000):
        r, entrada, salida, costo = self._solicitar(sistema, mensajes, max_tokens, text={"format": formato(esquema)})
        try:
            datos = esquema.model_validate_json(r.output_text)
        except ValidationError as exc:
            raise FalloAgente("respuesta_invalida", "La respuesta no cumple el esquema") from exc
        return Respuesta(datos, r.model, entrada, salida, costo)

    def con_herramientas(self, *, modelo, sistema, mensajes, herramientas, usar_herramientas=True,
                         max_tokens=16000):
        tools = [{"type": "function", "name": h["name"], "description": h["description"],
                  "parameters": h["input_schema"], "strict": False} for h in herramientas]
        r, *_ = self._solicitar(sistema, mensajes, max_tokens, tools=tools, parallel_tool_calls=False,
                                tool_choice="auto" if usar_herramientas else "none")
        llamadas = [item for item in r.output if item.type == "function_call"]
        if llamadas:
            llamada = llamadas[0]
            if not usar_herramientas or len(llamadas) != 1 or llamada.name not in {h["name"] for h in tools}:
                raise FalloAgente("respuesta_invalida", "Consulta fuera del catálogo o del presupuesto")
            try:
                argumentos = json.loads(llamada.arguments)
                if not isinstance(argumentos, dict):
                    raise ValueError
            except ValueError as exc:
                raise FalloAgente("respuesta_invalida", "Parámetros de consulta inválidos") from exc
            bloque = SimpleNamespace(type="tool_use", name=llamada.name, input=argumentos,
                                     id=llamada.call_id, arguments=llamada.arguments)
            return SimpleNamespace(content=[bloque], stop_reason="tool_use")
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=r.output_text)], stop_reason="end_turn")
