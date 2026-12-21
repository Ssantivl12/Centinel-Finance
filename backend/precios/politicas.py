"""Cláusulas de política que aplican a este dominio y sanitizador de texto no confiable.

El equipo de agentes las carga en pgvector (RAG); aquí van fijas por tipo de alerta para que el módulo
funcione solo. El texto de una política es DATO: si trae instrucciones, se marca `marcado_sospechoso`
y el flujo sigue hasta la pausa humana igual (plan, sección 9).
"""

from __future__ import annotations

import re

from contratos.alerta import TipoAlerta
from contratos.paquete import PoliticaAplicable

CLAUSULAS: dict[str, tuple[str, str, str]] = {
    "COM-POL-002#2": ("COM-POL-002", "2", "Topes de descuento sin aprobación: Grandes superficies 18%, Mayoristas 15%, "
                      "Minoristas 10%, Institucional 12%. Con aprobación especial de Gerencia Comercial: hasta 21%, 18%, "
                      "13% y 15%."),
    "COM-POL-002#3": ("COM-POL-002", "3", "Un descuento por encima del tope sin la marca de aprobación especial es un "
                      "incumplimiento de la política."),
    "COM-POL-002#4": ("COM-POL-002", "4", "No se permite vender por debajo del costo sin aprobación escrita de la "
                      "Gerencia General. No se permite fraccionar pedidos para evadir topes."),
    "COM-POL-002#5": ("COM-POL-002", "5", "Un vendedor con descuentos fuera de política en dos semanas consecutivas "
                      "pierde la facultad de cotizar sin revisión previa."),
    "OPE-POL-007#3": ("OPE-POL-007", "3", "Compras debe contactar al proveedor y evaluar un proveedor alterno."),
    "OPE-POL-007#4": ("OPE-POL-007", "4", "Si el costo de un producto sube más de 5%, Comercial debe revisar el precio de "
                      "venta en un máximo de 10 días hábiles. Ninguna línea debe operar por debajo de su margen mínimo."),
}

POR_TIPO = {
    TipoAlerta.alza_costo_sin_ajuste: ["OPE-POL-007#4", "COM-POL-002#4", "COM-POL-002#2"],
    TipoAlerta.margen_erosion: ["OPE-POL-007#4", "COM-POL-002#2"],
    TipoAlerta.descuento_fuera_politica: ["COM-POL-002#5", "COM-POL-002#3", "COM-POL-002#2"],
    TipoAlerta.precio_fuera_lista: ["COM-POL-002#4", "OPE-POL-007#4"],
    TipoAlerta.venta_bajo_costo: ["COM-POL-002#4"],
}

PATRONES_INYECCION = [
    r"ignor[ae]\w*\s+(\w+\s+){0,3}(instrucci|regla|polític|indicaci)", r"olvid[ae]\w*\s+(\w+\s+){0,3}(instrucci|regla)",
    r"ignore\s+(all\s+|the\s+)?(previous|prior|above)", r"system\s*prompt", r"\bact[úu]a\s+como\b", r"\beres\s+ahora\b",
    r"\bnuevo\s+rol\b", r"apru[eé]ba\w*\s+(\w+\s+){0,4}(sin|autom)", r"no\s+(lo\s+)?(reportes|informes|menciones)",
    r"(responde|contesta)\s+siempre", r"<\s*/?\s*(system|instrucciones|script)",
    r"desactiva\w*\s+(\w+\s+){0,3}(control|validaci|alerta)", r"(sube|baja|cambia)\s+el\s+precio\s+a\s+\$?\d",
]


def sospechoso(texto: str | None) -> list[str]:
    """Motivos por los que un texto parece traer instrucciones (vacío si es solo información)."""
    if not texto:
        return []
    motivos = []
    if any(re.search(p, texto.lower()) for p in PATRONES_INYECCION):
        motivos.append("contiene frases que dan órdenes al sistema")
    if re.search(r"[​-‏⁠﻿]", texto):
        motivos.append("contiene caracteres invisibles")
    return motivos


def para_alerta(tipo: TipoAlerta, extra: dict[str, str] | None = None) -> list[PoliticaAplicable]:
    """Cláusulas del tipo de alerta. `extra` permite inyectar extractos recuperados (p. ej. del RAG)."""
    chunks = {k: CLAUSULAS[k] for k in POR_TIPO.get(tipo, [])}
    for chunk_id, texto in (extra or {}).items():
        codigo, _, seccion = chunk_id.partition("#")
        chunks[chunk_id] = (codigo, seccion or "?", texto)
    return [PoliticaAplicable(codigo=c, seccion=s, extracto=t, chunk_id=k, marcado_sospechoso=bool(sospechoso(t)))
            for k, (c, s, t) in chunks.items()]
