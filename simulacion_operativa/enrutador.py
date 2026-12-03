"""Entrega directa y por lotes de hechos conocidos. No depende de Centinel."""

import json
import os
from collections.abc import Iterable
from dataclasses import asdict
from datetime import datetime, timedelta
from itertools import groupby
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from time import monotonic, sleep

from .operacion import COLOMBIA, Evento


FORMATO_LOTE = "%Y%m%dT%H%M%S%z"


def carpeta_corrida(lago: Path, corrida: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", corrida):
        raise ValueError("Use de 1 a 64 letras, dígitos, guiones o guiones bajos en la corrida")
    return lago / corrida


def json_linea(valor) -> str:
    return json.dumps(valor, ensure_ascii=False, separators=(",", ":")) + "\n"


def publicar_archivo(destino: Path, contenido: str):
    """Publica un archivo completo sin sobrescribir versiones de otra corrida."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destino.parent, suffix=".part", delete=False) as temporal:
        nombre = Path(temporal.name)
        try:
            temporal.write(contenido.encode("utf-8"))
            temporal.flush()
            os.fsync(temporal.fileno())
            temporal.close()
            try:
                os.link(nombre, destino)
            except FileExistsError:
                if destino.read_text(encoding="utf-8") != contenido:
                    raise ValueError(f"El archivo {destino} ya contiene otra versión") from None
        finally:
            nombre.unlink(missing_ok=True)


class Ritmo:
    def __init__(self, inicio: datetime, velocidad: float):
        self.inicio = inicio
        self.velocidad = velocidad
        self.arranque = None

    def esperar(self, momento: datetime):
        if self.velocidad == 0 or momento < self.inicio:
            return
        if self.arranque is None:
            self.arranque = monotonic()
        objetivo = self.arranque + (momento - self.inicio).total_seconds() / self.velocidad
        demora = objetivo - monotonic()
        if demora > 0:
            sleep(demora)


def _entrega(evento: Evento, momento: datetime) -> dict:
    return {**asdict(evento), "disponible_en": momento.isoformat()}


def _conocido(evento: Evento) -> datetime:
    return datetime.fromisoformat(evento.conocido_en)


def enrutar(
    eventos: Iterable[Evento],
    ritmo: Ritmo,
    *,
    carpeta: Path | None = None,
    minutos_lote: int = 5,
    retraso: int = 0,
):
    """Entrega los hechos o publica microbatches al alcanzar su hora observable."""
    if carpeta is None:
        for evento in eventos:
            momento = _conocido(evento)
            ritmo.esperar(momento)
            yield _entrega(evento, momento)
        return

    if not 1 <= minutos_lote <= 1440 or retraso < 0:
        raise ValueError("El lote debe durar entre 1 y 1440 minutos y el retraso ser no negativo")
    ancho = minutos_lote * 60

    def publicar_en(evento):
        corte = int(_conocido(evento).timestamp()) // ancho * ancho + ancho + retraso * 60
        return datetime.fromtimestamp(corte, COLOMBIA)

    for momento, lote in groupby(eventos, key=publicar_en):
        contenido = "".join(json_linea(_entrega(evento, momento)) for evento in lote)
        ritmo.esperar(momento)
        publicar_archivo(carpeta / f"{momento.strftime(FORMATO_LOTE)}.jsonl", contenido)


def leer_lago(carpeta: Path, hasta: datetime | None = None):
    """Lee lotes publicados hasta el corte y devuelve una entrega por identidad."""
    if not carpeta.is_dir():
        raise ValueError(f"No existe la corrida {carpeta.name}")
    if hasta is not None and hasta.utcoffset() is None:
        raise ValueError("Indique la zona horaria del corte")
    vistos = {}
    for ruta in sorted(carpeta.glob("*.jsonl")):
        publicacion = datetime.strptime(ruta.stem, FORMATO_LOTE)
        if hasta is not None and publicacion > hasta:
            break
        with ruta.open(encoding="utf-8") as lote:
            for linea in lote:
                entrega = json.loads(linea)
                conocido = datetime.fromisoformat(entrega["conocido_en"])
                disponible = datetime.fromisoformat(entrega["disponible_en"])
                ocurrido = datetime.fromisoformat(entrega["ocurrio_en"])
                if disponible != publicacion or not ocurrido <= conocido <= disponible:
                    raise ValueError(f"Horas incompatibles en {ruta.name}")
                identidad = entrega["id_evento"]
                hecho = {campo: dato for campo, dato in entrega.items() if campo != "disponible_en"}
                anterior = vistos.get(identidad)
                if anterior is None:
                    vistos[identidad] = hecho
                    yield entrega
                elif anterior != hecho:
                    raise ValueError(f"El evento {identidad} tiene contenido contradictorio")
