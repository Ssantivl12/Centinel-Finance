"""Migración de un volumen antiguo sobre una copia desechable de la base del kit; nunca toca la original."""
import os
import uuid

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from herramientas.migrar_plataforma import migrar

ADMIN = os.getenv('TEST_APP_ADMIN_URL')
pytestmark = [pytest.mark.db, pytest.mark.skipif(not ADMIN, reason='Falta TEST_APP_ADMIN_URL para copiar la base del kit')]
KIT = os.getenv('TEST_KIT_DATABASE', 'centinela')


@pytest.fixture
def copia_antigua():
    nombre = 'centinela_migracion_' + uuid.uuid4().hex[:12]
    with psycopg.connect(ADMIN, autocommit=True) as admin:
        try:
            admin.execute(sql.SQL('CREATE DATABASE {} TEMPLATE {}').format(sql.Identifier(nombre), sql.Identifier(KIT)))
        except psycopg.errors.ObjectInUse:
            pytest.skip(f'La base {KIT} tiene conexiones abiertas; no se puede usar como plantilla')
        url = make_conninfo(ADMIN, dbname=nombre)
        try:
            with psycopg.connect(url, autocommit=True) as c:
                c.execute('DROP SCHEMA IF EXISTS centinela_conocimiento CASCADE')
                c.execute('DROP SCHEMA IF EXISTS centinela_app CASCADE')
                for vista in ('v_eventos_pedidos', 'v_lineas_cliente', 'v_catalogo_cliente', 'v_stock_historico',
                              'v_precios_historicos', 'v_costos_historicos'):
                    c.execute(sql.SQL('DROP VIEW IF EXISTS centinela.{}').format(sql.Identifier(vista)))
                c.execute('ALTER EXTENSION vector SET SCHEMA centinela')
            yield url
        finally:
            admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(nombre)))


def test_migracion_pone_al_dia_un_volumen_antiguo_y_es_repetible(copia_antigua):
    migrar(copia_antigua)
    migrar(copia_antigua)
    with psycopg.connect(copia_antigua) as c:
        esquema = c.execute("SELECT extnamespace::regnamespace::text FROM pg_extension WHERE extname='vector'").fetchone()[0]
        vistas = {r[0] for r in c.execute("SELECT table_name FROM information_schema.views WHERE table_schema='centinela'")}
        tablas = {r[0] for r in c.execute("SELECT table_schema||'.'||table_name FROM information_schema.tables "
                                          "WHERE table_schema IN ('centinela_app','centinela_conocimiento')")}
        columnas = {r[0] for r in c.execute("SELECT column_name FROM information_schema.columns "
                                            "WHERE table_schema='centinela' AND table_name='v_eventos_pedidos'")}
    assert esquema == 'public'
    assert {'v_eventos_pedidos', 'v_lineas_cliente', 'v_catalogo_cliente', 'v_stock_historico',
            'v_precios_historicos', 'v_costos_historicos', 'v_pricing_pedidos', 'v_facturas'} <= vistas
    assert {'centinela_app.estado', 'centinela_conocimiento.fragmentos'} <= tablas
    assert 'canal' in columnas
