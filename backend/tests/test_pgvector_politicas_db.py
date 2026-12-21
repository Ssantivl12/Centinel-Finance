"""Integración real optativa; use una base de pruebas dedicada sin índice existente."""
import os
from datetime import date
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

from conocimiento.catalogo import cargar_catalogo
from conocimiento.embeddings import huella_catalogo, preparar
from conocimiento.vectorial import IndiceNoDisponible, buscar, indexar
from tests.test_vectores_politicas import GeneradorFalso

URL = os.getenv('POLITICAS_TEST_DATABASE_URL')
pytestmark = [pytest.mark.db, pytest.mark.skipif(not URL, reason='Falta POLITICAS_TEST_DATABASE_URL (base dedicada)')]


@pytest.fixture
def conexion():
    with psycopg.connect(URL, autocommit=True, row_factory=dict_row, connect_timeout=3) as c:
        existente = c.execute("SELECT to_regclass('centinela_conocimiento.indice') AS tabla").fetchone()['tabla']
        if existente and c.execute('SELECT 1 FROM centinela_conocimiento.indice').fetchone():
            pytest.skip('La base ya contiene un índice: se preserva sin modificarlo')
        fragmentos = c.execute("SELECT to_regclass('centinela_conocimiento.fragmentos') AS tabla").fetchone()['tabla']
        if fragmentos and c.execute('SELECT 1 FROM centinela_conocimiento.fragmentos LIMIT 1').fetchone():
            pytest.skip('La base ya contiene fragmentos: se preservan sin modificarlos')
        migracion = Path(__file__).resolve().parents[2] / 'infra/db/08_politicas_vector.sql'
        c.execute(migracion.read_text(encoding='utf-8'))
        c.execute(migracion.read_text(encoding='utf-8'))
        try:
            yield c
        finally:
            with c.transaction():
                c.execute('DELETE FROM centinela_conocimiento.fragmentos')
                c.execute('DELETE FROM centinela_conocimiento.indice')


def test_sql_indexacion_coseno_modulos_vigencia_y_versiones(conexion):
    fragmentos = cargar_catalogo()
    nueva = next(f for f in fragmentos if f.codigo == 'FIN-POL-004').model_copy(
        update={'version': 4, 'vigente_desde': date(2026, 8, 1)})
    todos = (*fragmentos, nueva)
    modelo = GeneradorFalso()
    artefacto, _ = preparar(todos, modelo)
    assert indexar(conexion, artefacto)
    assert not indexar(conexion, artefacto)
    assert conexion.execute('SELECT count(*) AS n FROM centinela_conocimiento.fragmentos').fetchone()['n'] == 44
    def consultar(modulo, corte):
        return buscar(conexion, modulo=modulo, corte=corte, consulta='prueba', generador=modelo,
                      catalogo_sha256=artefacto.catalogo_sha256, limite=20)
    assert not consultar('mora', date(2025, 12, 31)).resultados
    anterior = consultar('mora', date(2026, 7, 31)).resultados
    assert len(anterior) == 16 and all(r.fragmento.version == 3 for r in anterior)
    posterior = consultar('mora', date(2026, 8, 1)).resultados
    assert len(posterior) == 1 and posterior[0].fragmento.version == 4
    comercial = consultar('descuentos', date(2026, 9, 30)).resultados
    assert len(comercial) == 11 and all(r.fragmento.codigo == 'COM-POL-002' for r in comercial)
    assert comercial[0].similitud == pytest.approx(1)
    assert [r.similitud for r in comercial] == sorted((r.similitud for r in comercial), reverse=True)


def test_sql_reindexacion_atomica_y_fuente_obsoleta(conexion):
    original = cargar_catalogo()
    artefacto, _ = preparar(original, GeneradorFalso())
    indexar(conexion, artefacto)
    nuevo = (*original[:-1], original[-1].model_copy(update={'contenido': 'Regla actualizada'}))
    actualizado, _ = preparar(nuevo, GeneradorFalso(), artefacto)
    with pytest.raises(RuntimeError):
        with conexion.transaction():
            indexar(conexion, actualizado)
            raise RuntimeError('simular fallo antes del commit')
    assert conexion.execute('SELECT contenido_sha256 FROM centinela_conocimiento.indice').fetchone()['contenido_sha256'] == artefacto.contenido_sha256
    assert indexar(conexion, actualizado)
    with pytest.raises(IndiceNoDisponible, match='desactualizado'):
        buscar(conexion, modulo='mora', corte=date(2026, 9, 30), consulta='mora', generador=GeneradorFalso(),
               catalogo_sha256=huella_catalogo(original))
