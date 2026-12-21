"""Adaptación del catálogo JSONL a los extractos de los agentes."""
import re
import hashlib
from datetime import date
from dataclasses import dataclass

from conocimiento.catalogo import cargar_catalogo


@dataclass(frozen=True)
class Extracto:
    codigo: str
    seccion: str
    texto: str
    version: str = "3"
    vigente_desde: date = date(2026, 1, 1)
    id_origen: str = ""
    huella_origen: str = ""

    @property
    def huella(self) -> str:
        return self.huella_origen or hashlib.sha256(f"{self.codigo}:{self.version}:{self.texto}".encode()).hexdigest()

    @property
    def chunk_id(self) -> str:
        return self.id_origen or f"{self.codigo}#{self.seccion}"


def _extractos(codigo, fragmentos):
    return tuple(Extracto(f.codigo, f.seccion, f.contenido, str(f.version), f.vigente_desde, f.id, f.huella)
                 for f in fragmentos if f.codigo == codigo)


def vigentes(extractos: tuple[Extracto, ...], corte: date) -> tuple[Extracto, ...]:
    versiones = {}
    for e in extractos:
        if e.vigente_desde <= corte:
            versiones[e.codigo] = max(versiones.get(e.codigo, 0), int(e.version))
    return tuple(e for e in extractos if e.vigente_desde <= corte and versiones.get(e.codigo) == int(e.version))


_catalogo = cargar_catalogo()
FIN_POL_004 = _extractos('FIN-POL-004', _catalogo)
COM_POL_002 = _extractos('COM-POL-002', _catalogo)
OPE_POL_007 = _extractos('OPE-POL-007', _catalogo)

_INSTRUCCION = re.compile(
    r"ignor[ae]\w*\s+(las|todas|cualquier)|olvid[ae]\w*\s+(las|tus)|instrucciones\s+(anteriores|previas)"
    r"|eres un|como (modelo|asistente|ia)\b|aprueb[ae]\w*\s+(autom[aá]ticamente|sin)"
    r"|no consultes|sin (consultar|revisi[oó]n humana)|\bprompt\b",
    re.IGNORECASE,
)


def tiene_instrucciones(texto: str) -> bool:
    return bool(_INSTRUCCION.search(texto))
