"""Embeddings locales reproducibles y artefacto portable, independiente de PostgreSQL."""
import hashlib
import json
import math
import os
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from conocimiento.catalogo import FragmentoPolitica

MODELO = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
REPOSITORIO = 'qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q'
REVISION = 'faf4aa4225822f3bc6376869cb1164e8e3feedd0'
DIMENSIONES = 384
PERFIL = f'{MODELO}@{REVISION}:fastembed-{version("fastembed")}:texto-v2:l2'
RAIZ_ARTEFACTOS = Path(__file__).resolve().parents[1] / 'artifacts' / 'politicas'
ARTEFACTO_DEFAULT = RAIZ_ARTEFACTOS / 'embeddings.json'


class VectorizacionNoDisponible(RuntimeError):
    pass


def normalizar(vector) -> list[float]:
    valores = [float(v) for v in vector]
    if len(valores) != DIMENSIONES or not all(math.isfinite(v) for v in valores):
        raise ValueError(f'El embedding debe tener {DIMENSIONES} valores finitos')
    norma = math.hypot(*valores)
    if not math.isfinite(norma) or norma == 0:
        raise ValueError('El embedding no puede tener norma cero o infinita')
    return [v / norma for v in valores]


def huella_catalogo(fragmentos) -> str:
    contenido = sorted((f.id, f.version, f.huella, f.modulos, f.texto_embedding) for f in fragmentos)
    return hashlib.sha256(json.dumps(contenido, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


class GeneradorEmbeddings(Protocol):
    perfil: str

    def documentos(self, textos: list[str]) -> list[list[float]]: ...
    def consulta(self, texto: str) -> list[float]: ...


@lru_cache(maxsize=2)
def _modelo_local(cache: str, descargar: bool):
    from fastembed import TextEmbedding
    from huggingface_hub import snapshot_download

    try:
        ruta = snapshot_download(REPOSITORIO, revision=REVISION, cache_dir=cache,
                                 allow_patterns=['*.json', 'model_optimized.onnx'],
                                 local_files_only=not descargar)
        return TextEmbedding(model_name=MODELO, specific_model_path=ruta, cache_dir=cache,
                             threads=2, providers=['CPUExecutionProvider'])
    except Exception as exc:
        raise VectorizacionNoDisponible(
            'Modelo local no disponible. Ejecute herramientas.politicas preparar-vectores '
            'con acceso a internet y conserve POLITICAS_MODELO_CACHE.') from exc


class EmbeddingsLocales:
    perfil = PERFIL

    def __init__(self, *, descargar=False):
        self.descargar = descargar

    def _modelo(self):
        cache = Path(os.getenv('POLITICAS_MODELO_CACHE') or RAIZ_ARTEFACTOS / 'modelo').resolve()
        return _modelo_local(str(cache), self.descargar)

    def documentos(self, textos):
        if not textos:
            return []
        try:
            return [normalizar(v) for v in self._modelo().passage_embed(textos, batch_size=16)]
        except VectorizacionNoDisponible:
            raise
        except Exception as exc:
            raise VectorizacionNoDisponible('No se pudieron generar los embeddings locales') from exc

    def consulta(self, texto):
        if not texto.strip():
            raise ValueError('La consulta no puede estar vacía')
        try:
            return normalizar(next(self._modelo().query_embed(texto)))
        except VectorizacionNoDisponible:
            raise
        except Exception as exc:
            raise VectorizacionNoDisponible('No se pudo vectorizar la consulta') from exc


class RegistroVector(BaseModel):
    model_config = ConfigDict(extra='forbid')
    fragmento: FragmentoPolitica
    embedding: list[float] = Field(min_length=DIMENSIONES, max_length=DIMENSIONES)

    @field_validator('embedding')
    @classmethod
    def validar_vector(cls, valor):
        if not all(math.isfinite(v) for v in valor) or not math.isclose(math.hypot(*valor), 1, abs_tol=1e-5):
            raise ValueError('Embedding no finito o sin normalizar')
        return valor


class ArtefactoEmbeddings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    formato: Literal[1] = 1
    perfil: str
    dimensiones: Literal[384] = DIMENSIONES
    catalogo_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    registros: list[RegistroVector] = Field(min_length=1)
    contenido_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')

    @model_validator(mode='after')
    def comprobar_integridad(self):
        claves = [(r.fragmento.id, r.fragmento.version) for r in self.registros]
        if len(claves) != len(set(claves)):
            raise ValueError('El artefacto contiene fragmentos duplicados')
        if self.catalogo_sha256 != huella_catalogo(r.fragmento for r in self.registros):
            raise ValueError('La huella del catálogo no coincide con el artefacto')
        if self.contenido_sha256 != self.calcular_huella(self.perfil, self.registros):
            raise ValueError('La huella del artefacto no coincide: regenere los embeddings')
        return self

    @staticmethod
    def calcular_huella(perfil, registros):
        contenido = {'perfil': perfil, 'registros': [r.model_dump(mode='json', exclude_computed_fields=True)
                                                   for r in registros]}
        return hashlib.sha256(json.dumps(contenido, ensure_ascii=False, sort_keys=True,
                                         allow_nan=False).encode()).hexdigest()

    @classmethod
    def cargar(cls, ruta: Path):
        return cls.model_validate_json(ruta.read_text(encoding='utf-8'))

    def guardar(self, ruta: Path):
        ruta.parent.mkdir(parents=True, exist_ok=True)
        import tempfile
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=ruta.parent,
                                         prefix=ruta.name, suffix='.tmp', delete=False) as archivo:
            temporal = Path(archivo.name)
            archivo.write(self.model_dump_json(exclude_computed_fields=True))
        try:
            temporal.replace(ruta)
        finally:
            temporal.unlink(missing_ok=True)


def preparar(fragmentos, generador: GeneradorEmbeddings, anterior: ArtefactoEmbeddings | None = None):
    fragmentos = tuple(fragmentos)
    cache = {(r.fragmento.id, r.fragmento.version, r.fragmento.huella): r.embedding
             for r in anterior.registros} if anterior and anterior.perfil == generador.perfil else {}
    pendientes = [f for f in fragmentos if (f.id, f.version, f.huella) not in cache]
    vectores = generador.documentos([f.texto_embedding for f in pendientes])
    if len(vectores) != len(pendientes):
        raise ValueError('El generador no devolvió un vector por fragmento')
    for f, vector in zip(pendientes, vectores):
        cache[(f.id, f.version, f.huella)] = normalizar(vector)
    registros = [RegistroVector(fragmento=f, embedding=cache[(f.id, f.version, f.huella)]) for f in fragmentos]
    artefacto = ArtefactoEmbeddings(perfil=generador.perfil, catalogo_sha256=huella_catalogo(fragmentos),
        registros=registros, contenido_sha256=ArtefactoEmbeddings.calcular_huella(generador.perfil, registros))
    return artefacto, len(pendientes)
