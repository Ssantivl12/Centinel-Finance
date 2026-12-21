"""Exporta el contrato de la API con uv run python -m plataforma.exportar_openapi."""

import json
from pathlib import Path

from plataforma.app import app

DESTINO = Path(__file__).resolve().parents[1] / "openapi.json"

if __name__ == "__main__":
    DESTINO.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"OpenAPI escrito en {DESTINO}")
