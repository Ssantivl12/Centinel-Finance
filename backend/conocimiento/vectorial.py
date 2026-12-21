"""Indexación transaccional y recuperación pgvector con aislamiento por módulo y fecha."""
import json
import os
from datetime import date

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from conocimiento.catalogo import FragmentoPolitica, MODULOS, Modulo, cargar_catalogo
from conocimiento.embeddings import (DIMENSIONES, PERFIL, ArtefactoEmbeddings, EmbeddingsLocales,
                                      huella_catalogo, normalizar)


class IndiceNoDisponible(RuntimeError):
    pass


class CoincidenciaPolitica(BaseModel):
    fragmento: FragmentoPolitica
    similitud: float = Field(ge=-1, le=1, description='Similitud coseno; no es probabilidad de cumplimiento')


class ResultadoBusqueda(BaseModel):
    modulo: Modulo | None = Field(description='None: todas las políticas vigentes')
    corte: date
    perfil: str
    catalogo_sha256: str
    resultados: list[CoincidenciaPolitica]


def _vector_literal(vector):
    return json.dumps(normalizar(vector), allow_nan=False)


def indexar(conexion, artefacto: ArtefactoEmbeddings) -> bool:
    """Sin DDL. El llamador confirma la transacción; un fallo revierte toda la actualización."""
    if artefacto.perfil != PERFIL:
        raise ValueError('El perfil del artefacto no coincide con el modelo instalado; regenérelo')
    with conexion.transaction():
        conexion.execute('SELECT pg_advisory_xact_lock(814207384)')
        actual = conexion.execute('SELECT contenido_sha256 FROM centinela_conocimiento.indice WHERE id=1').fetchone()
        if actual and actual['contenido_sha256'] == artefacto.contenido_sha256:
            return False
        conexion.execute('DELETE FROM centinela_conocimiento.fragmentos')
        with conexion.cursor() as cursor:
            cursor.executemany('''
                INSERT INTO centinela_conocimiento.fragmentos
                    (chunk_id, version, codigo, vigente_desde, modulos, huella, fragmento, embedding)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::public.vector)
            ''', [(r.fragmento.id, r.fragmento.version, r.fragmento.codigo, r.fragmento.vigente_desde,
                   r.fragmento.modulos, r.fragmento.huella,
                   Jsonb(r.fragmento.model_dump(mode='json', exclude_computed_fields=True)),
                   _vector_literal(r.embedding)) for r in artefacto.registros])
        conexion.execute('''
            INSERT INTO centinela_conocimiento.indice
                (id, perfil, dimensiones, catalogo_sha256, contenido_sha256, fragmentos)
            VALUES (1, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET perfil=excluded.perfil, dimensiones=excluded.dimensiones,
                catalogo_sha256=excluded.catalogo_sha256, contenido_sha256=excluded.contenido_sha256,
                fragmentos=excluded.fragmentos, actualizado_en=now()
        ''', (artefacto.perfil, DIMENSIONES, artefacto.catalogo_sha256,
              artefacto.contenido_sha256, len(artefacto.registros)))
    return True


SQL_BUSQUEDA = '''
    WITH versiones AS (
        SELECT codigo, max(version) AS version
        FROM centinela_conocimiento.fragmentos
        WHERE vigente_desde <= %(corte)s GROUP BY codigo
    )
    SELECT f.fragmento, 1 - (f.embedding OPERATOR(public.<=>) %(vector)s::public.vector) AS similitud
    FROM centinela_conocimiento.fragmentos f
    JOIN versiones v ON v.codigo=f.codigo AND v.version=f.version
    WHERE (%(modulo)s::text IS NULL OR %(modulo)s::text = ANY(f.modulos)) AND f.vigente_desde <= %(corte)s
    ORDER BY f.embedding OPERATOR(public.<=>) %(vector)s::public.vector
    LIMIT %(limite)s
'''


def buscar(conexion, *, modulo: Modulo | None, corte: date, consulta: str, generador, catalogo_sha256: str,
           limite=8, similitud_minima=0.0) -> ResultadoBusqueda:
    if (modulo is not None and modulo not in MODULOS) or not 1 <= limite <= 20 or not 0 <= similitud_minima <= 1:
        raise ValueError('Módulo, límite o similitud mínima inválidos')
    if not consulta.strip() or len(consulta) > 2000:
        raise ValueError('La consulta debe tener entre 1 y 2000 caracteres')
    with conexion.transaction():
        conexion.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        conexion.execute("SET LOCAL statement_timeout = '5s'")
        meta = conexion.execute('SELECT * FROM centinela_conocimiento.indice WHERE id=1').fetchone()
        if not meta:
            raise IndiceNoDisponible('Índice vacío. Prepare los vectores y ejecute indexar.')
        if meta['perfil'] != generador.perfil or meta['dimensiones'] != DIMENSIONES:
            raise IndiceNoDisponible('Modelo del índice incompatible; prepare e indexe con el modelo actual.')
        if meta['catalogo_sha256'] != catalogo_sha256:
            raise IndiceNoDisponible('Índice desactualizado respecto al catálogo; prepare e indexe nuevamente.')
        vector = _vector_literal(generador.consulta(consulta))
        conexion.execute('SET LOCAL hnsw.ef_search = 100')
        conexion.execute("SET LOCAL hnsw.iterative_scan = 'strict_order'")
        filas = conexion.execute(SQL_BUSQUEDA, {'corte': corte, 'modulo': modulo,
            'vector': vector, 'limite': limite}).fetchall()
        resultados = [CoincidenciaPolitica(fragmento=FragmentoPolitica.model_validate(f['fragmento']),
                        similitud=max(-1., min(1., float(f['similitud']))))
                      for f in filas if f['similitud'] >= similitud_minima]
    return ResultadoBusqueda(modulo=modulo, corte=corte, perfil=meta['perfil'],
                             catalogo_sha256=meta['catalogo_sha256'], resultados=resultados)


def url_busqueda():
    url = os.getenv('POLITICAS_DATABASE_URL') or os.getenv('DATABASE_URL')
    if not url:
        raise IndiceNoDisponible('Configure POLITICAS_DATABASE_URL o DATABASE_URL cuando PostgreSQL esté disponible.')
    return url


def buscar_configurado(*, modulo, corte, consulta, limite=8, similitud_minima=0.0):
    url = url_busqueda()
    try:
        with psycopg.connect(url, autocommit=True, row_factory=dict_row, connect_timeout=3) as conexion:
            return buscar(conexion, modulo=modulo, corte=corte, consulta=consulta,
                          generador=EmbeddingsLocales(), catalogo_sha256=huella_catalogo(cargar_catalogo()),
                          limite=limite, similitud_minima=similitud_minima)
    except psycopg.Error as exc:
        raise IndiceNoDisponible('PostgreSQL/pgvector no disponible. Revise conexión y migración 08.') from exc


def indexar_configurado(artefacto):
    url = os.getenv('POLITICAS_INDEX_DATABASE_URL') or os.getenv('APP_DATABASE_URL')
    if not url:
        raise IndiceNoDisponible('Configure POLITICAS_INDEX_DATABASE_URL o APP_DATABASE_URL para indexar.')
    if artefacto.catalogo_sha256 != huella_catalogo(cargar_catalogo()):
        raise ValueError('El artefacto no representa el catálogo completo actual; prepare-vectores nuevamente')
    try:
        with psycopg.connect(url, autocommit=True, row_factory=dict_row, connect_timeout=3) as conexion:
            return indexar(conexion, artefacto)
    except psycopg.Error as exc:
        raise IndiceNoDisponible('No se pudo indexar. Revise migración 08 y permisos de escritura.') from exc
