"""Contrato de inferencia, selección de proveedor y cliente de Anthropic."""

import os
import re
from dataclasses import dataclass
from collections.abc import Callable
from typing import Any, Generic, Protocol, TypeVar

import anthropic
import pydantic

from agentes.errores import FalloAgente

MODELO_RAZONAR = "claude-sonnet-5-5"
MODELO_RAPIDO = "claude-haiku-4-5"
MODELO_INFORME = "claude-opus-5-5"
MODELO_CHAT = MODELO_INFORME
PRECIOS = {MODELO_RAZONAR: (2.0, 10.0), MODELO_RAPIDO: (1.0, 5.0), MODELO_INFORME: (4.0, 20.0)}
RESPALDO: dict[str, Any] = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}

T = TypeVar("T", bound=pydantic.BaseModel)


@dataclass(frozen=True)
class Respuesta(Generic[T]):
    datos: T
    modelo: str
    tokens_entrada: int
    tokens_salida: int
    costo_usd: float | None


class ClienteModelo(Protocol):
    def estructurado(self, *, modelo: str, sistema: str, mensajes: list[dict[str, Any]],
                     esquema: type[T], max_tokens: int = 16000) -> Respuesta[T]: ...


def cliente_anthropic(**opciones: Any) -> anthropic.Anthropic:
    """Cliente del SDK. Una clave de organización (sk-ant-usr-…) exige elegir workspace en cada solicitud:
    ANTHROPIC_WORKSPACE_ID lo envía como encabezado. El SDK solo lo lee en otros modos de autenticación."""
    workspace = os.environ.get('ANTHROPIC_WORKSPACE_ID')
    return anthropic.Anthropic(default_headers={'anthropic-workspace-id': workspace} if workspace else None, **opciones)


def costo(modelo: str, entrada: int, salida: int) -> float:
    precio_entrada, precio_salida = PRECIOS.get(modelo, PRECIOS[MODELO_RAZONAR])
    return round((entrada * precio_entrada + salida * precio_salida) / 1_000_000, 6)


class ClaudeAnthropic:
    def __init__(self, cliente: Any = None, registrar_uso: Callable[[dict], None] | None = None) -> None:
        self._cliente = cliente or cliente_anthropic(max_retries=2, timeout=120.0)
        self._registrar_uso = registrar_uso

    def con_registro(self, registrar_uso: Callable[[dict], None]) -> 'ClaudeAnthropic':
        return ClaudeAnthropic(cliente=self._cliente, registrar_uso=registrar_uso)

    def estructurado(self, *, modelo: str, sistema: str, mensajes: list[dict[str, Any]],
                     esquema: type[T], max_tokens: int = 16000) -> Respuesta[T]:
        extra = RESPALDO if modelo in (MODELO_RAZONAR, MODELO_INFORME) else {}
        try:
            respuesta = self._cliente.beta.messages.parse(
                model=modelo, max_tokens=max_tokens, system=sistema, messages=mensajes,
                output_format=esquema, **extra)
        except pydantic.ValidationError as error:
            raise FalloAgente("respuesta_invalida",
                              f"La respuesta no cumple el esquema ({error.error_count()} errores)") from error
        except anthropic.APIConnectionError as error:
            raise FalloAgente("modelo_no_disponible", "No hubo conexión con la API de Claude") from error
        except anthropic.APIStatusError as error:
            raise FalloAgente("modelo_no_disponible", f"La API de Claude respondió {error.status_code}") from error

        self._registrar(respuesta)
        if respuesta.stop_reason == "refusal":
            categoria = respuesta.stop_details.category if respuesta.stop_details else None
            raise FalloAgente("rechazo_del_modelo", f"El modelo declinó la solicitud (categoría: {categoria})")
        if respuesta.stop_reason == "max_tokens" or respuesta.parsed_output is None:
            raise FalloAgente("respuesta_invalida", f"Respuesta incompleta (stop_reason={respuesta.stop_reason})")
        uso = respuesta.usage
        return Respuesta(datos=respuesta.parsed_output, modelo=respuesta.model,
                         tokens_entrada=uso.input_tokens, tokens_salida=uso.output_tokens,
                         costo_usd=costo(respuesta.model, uso.input_tokens, uso.output_tokens))

    def con_herramientas(self, *, modelo: str, sistema: str, mensajes: list[dict[str, Any]],
                         herramientas: list[dict[str, Any]], usar_herramientas: bool = True,
                         esfuerzo: str = "medium", max_tokens: int = 16000) -> Any:
        """Un turno con herramientas de cliente; quien llama ejecuta los tool_use y repite. Devuelve el mensaje
        del SDK tal cual: su `content` se reenvía sin cambios en el turno siguiente (bloques de razonamiento y
        de respaldo incluidos). `usar_herramientas=False` pide la respuesta final sin más llamadas."""
        extra = RESPALDO if modelo in (MODELO_RAZONAR, MODELO_INFORME) else {}
        try:
            respuesta = self._cliente.beta.messages.create(
                model=modelo, max_tokens=max_tokens, system=sistema, messages=mensajes, tools=herramientas,
                tool_choice={"type": "auto" if usar_herramientas else "none"},
                output_config={"effort": esfuerzo}, cache_control={"type": "ephemeral"}, **extra)
        except anthropic.APIConnectionError as error:
            raise FalloAgente("modelo_no_disponible", "No hubo conexión con la API de Claude") from error
        except anthropic.APIStatusError as error:
            raise FalloAgente("modelo_no_disponible", f"La API de Claude respondió {error.status_code}") from error
        self._registrar(respuesta, cache_propia=True)
        if respuesta.stop_reason == "refusal":
            categoria = respuesta.stop_details.category if respuesta.stop_details else None
            raise FalloAgente("rechazo_del_modelo", f"El modelo declinó la solicitud (categoría: {categoria})")
        if respuesta.stop_reason == "max_tokens":
            raise FalloAgente("respuesta_invalida", "La respuesta quedó incompleta (max_tokens)")
        return respuesta

    def _registrar(self, respuesta: Any, cache_propia: bool = False) -> None:
        """Sin tarifa conocida el costo queda en None. La caché solo se cotiza si la pidió esta llamada
        (ephemeral de 5 minutos: escribir cuesta 1,25 veces la entrada y leer, 0,1 veces)."""
        if not self._registrar_uso:
            return
        uso = respuesta.usage
        escritos = getattr(uso, 'cache_creation_input_tokens', 0) or 0
        leidos = getattr(uso, 'cache_read_input_tokens', 0) or 0
        precio = PRECIOS.get(re.sub(r'-\d{8}$', '', respuesta.model))
        conocido = precio and (cache_propia or not (escritos or leidos))
        self._registrar_uso({'proveedor': 'claude', 'modelo': respuesta.model,
            'tokens_entrada': uso.input_tokens + escritos + leidos, 'tokens_salida': uso.output_tokens,
            'costo_usd': round((uso.input_tokens * precio[0] + escritos * precio[0] * 1.25 + leidos * precio[0] * 0.1
                                + uso.output_tokens * precio[1]) / 1_000_000, 6) if conocido else None})


def proveedor_configurado():
    proveedor = os.getenv("CENTINELA_IA") or "anthropic"
    if proveedor not in ("anthropic", "openai"):
        raise ValueError("CENTINELA_IA debe ser anthropic u openai")
    clave = "OPENAI_API_KEY" if proveedor == "openai" else "ANTHROPIC_API_KEY"
    return proveedor if os.getenv(clave) else None


def cliente_modelo(registrar_uso=None):
    proveedor = proveedor_configurado()
    if proveedor == "openai":
        from agentes.gpt import ClienteGPT
        return ClienteGPT(registrar_uso=registrar_uso)
    if proveedor == "anthropic":
        return ClaudeAnthropic(registrar_uso=registrar_uso)
    return None
