"""Replay diario del Vigía SQL de cartera sobre el kit oficial y semillas del generador, sin LLM ni credenciales.

Cada dataset se carga en una base PostgreSQL desechable (se borra al terminar; nunca toca la base de la app):
  - avanza el reloj día a día como la API y guarda qué alertas aparecen, cuándo y en qué bandeja;
  - contrasta saldo abierto, vencido y días vencidos con la vista del propio kit (v_cartera_cliente) al cierre;
  - en las semillas, lee las etiquetas del generador solo después de detectar y mide si encontró al cliente sembrado.

    uv run python -m herramientas.evaluar_mora --kit ../data/Kit_Equipos --admin-url postgresql://centinela:...@localhost:5432/postgres \
        --semillas 7 17 29 123 --salida ../docs/modulos/cartera/evaluacion-kit.json
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from plataforma.almacen import Almacen
from vigia import vigia_postgres
from vigia.cartera import ESTADO_CARTERA, UMBRALES as UMBRALES_CARTERA
from vigia.mora import UMBRALES as UMBRALES_MORA

INFRA = Path(__file__).resolve().parents[2] / 'infra/db'
COPIA = re.compile(r"^\\copy (\w+) \(([^)]*)\) FROM '([^']+)' WITH \((.*)\);$")


@contextmanager
def base_desechable(admin_url: str, kit: Path, csv: Path):
    """Esquema y vistas del kit, sus CSV y las vistas de agentes de infra/db/02, en una base que se borra al salir."""
    nombre = 'centinela_eval_' + uuid.uuid4().hex[:12]
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(nombre)))
        url = make_conninfo(admin_url, dbname=nombre)
        try:
            with psycopg.connect(url, autocommit=True) as c:
                c.execute((kit / 'datos/sql/01_esquema.sql').read_text(encoding='utf-8'), prepare=False)
                c.execute('SET search_path TO centinela')
                for linea in (kit / 'datos/sql/02_carga.sql').read_text(encoding='utf-8').splitlines():
                    if not (m := COPIA.match(linea.strip())):
                        continue
                    tabla, columnas, archivo, opciones = m.groups()
                    origen = csv / Path(archivo).name
                    if not origen.exists() and tabla.startswith('ref_'):
                        origen = kit / 'datos/csv' / Path(archivo).name
                    with c.cursor().copy(f'COPY {tabla} ({columnas}) FROM STDIN WITH ({opciones})') as copia:
                        copia.write(origen.read_bytes())
                c.execute((kit / 'datos/sql/03_capa_semantica.sql').read_text(encoding='utf-8'), prepare=False)
                vistas = '\n'.join(l for l in (INFRA / '02_vistas_agentes.sql').read_text(encoding='utf-8').splitlines()
                                   if not l.startswith('GRANT'))
                c.execute(vistas, prepare=False)
            yield url
        finally:
            admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(nombre)))


def replay(url: str, desde: date, hasta: date) -> dict:
    """Mismo camino que POST /simulacion/avanzar con dias=1: un barrido del Vigía por día."""
    almacen = Almacen(None, ejemplos=False)
    almacen.fecha_simulada = desde - timedelta(days=1)
    vigia = vigia_postgres(url)
    creadas = {}
    while almacen.fecha_simulada < hasta:
        dia, nuevas = almacen.avanzar(1, vigia, None)
        creadas.update({a.alert_id: dia for a in nuevas})
    alertas = sorted(almacen.alertas.values(), key=lambda a: (creadas[a.alert_id], a.alert_id))
    digest = [a for a in alertas if a.bandeja == 'digest']
    return {
        'bandeja': [{'creada': creadas[a.alert_id].isoformat(), 'alert_id': a.alert_id, 'tipo': str(a.tipo),
                     'cliente': a.entidad.entidad_id, 'severidad': str(a.severidad), 'monto_cop': a.impacto.monto_cop,
                     'titulo': a.titulo, 'avisos_fusionados': a.alertas_agrupadas}
                    for a in alertas if a.bandeja == 'bandeja'],
        'digest': {'total': len(digest), 'clientes': len({a.entidad.entidad_id for a in digest}),
                   'por_tipo': dict(Counter(str(a.tipo) for a in digest)),
                   'por_severidad': dict(Counter(str(a.severidad) for a in digest))},
        'tendencias': [{'cliente': a.entidad.entidad_id, 'creada': creadas[a.alert_id].isoformat()}
                       for a in alertas if a.tipo == 'mora_creciente'],
        'fusiones': [{'alert_id': e.alert_id, **e.datos} for e in almacen.bitacora if e.tipo == 'alerta_fusionada'],
    }


def contraste_kit(url: str) -> dict:
    """Oráculo independiente: la vista v_cartera_cliente del kit, escrita por sus autores, en su fecha de corte."""
    with psycopg.connect(url) as c:
        corte = c.execute('SELECT centinela.fecha_corte()').fetchone()[0]
        nuestro = {r[0]: r[1:] for r in c.execute(
            'SELECT cliente_id, saldo_abierto_cop, saldo_vencido_cop, max_dias_vencido FROM (' + ESTADO_CARTERA + ') x',
            {'corte': corte, 'cliente_id': None})}
        kit = {r[0]: r[1:] for r in c.execute(
            'SELECT cliente_id, round(saldo_abierto)::bigint, round(saldo_vencido)::bigint, max_dias_vencido '
            'FROM centinela.v_cartera_cliente WHERE saldo_abierto > 0')}
    diferencias = sorted(k for k in nuestro.keys() | kit.keys() if nuestro.get(k) != kit.get(k))
    return {'corte': corte.isoformat(), 'clientes_con_saldo': len(kit), 'clientes_con_diferencias': len(diferencias),
            'ejemplos_diferencias': diferencias[:5],
            'vencido_total_cop': {'centinela': sum(v[1] for v in nuestro.values()), 'kit': sum(v[1] for v in kit.values())}}


def evaluar(admin_url: str, kit: Path, csv: Path, desde: date, hasta: date) -> dict:
    with base_desechable(admin_url, kit, csv) as url:
        return {'replay': replay(url, desde, hasta), 'contraste_kit': contraste_kit(url)}


def sembrado(evaluacion: dict, cliente: str) -> dict:
    """Se llama después de detectar: el detector nunca ve la etiqueta."""
    tendencia = next((t['creada'] for t in evaluacion['replay']['tendencias'] if t['cliente'] == cliente), None)
    return {'cliente': cliente, 'tendencia_detectada': tendencia is not None, 'primera_alerta_tendencia': tendencia,
            'en_bandeja': any(b['cliente'] == cliente for b in evaluacion['replay']['bandeja']),
            'otras_tendencias': [t for t in evaluacion['replay']['tendencias'] if t['cliente'] != cliente]}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--kit', type=Path, required=True)
    p.add_argument('--admin-url', default=os.environ.get('TEST_APP_ADMIN_URL'),
                   help='Usuario con CREATE DATABASE; por defecto TEST_APP_ADMIN_URL')
    p.add_argument('--desde', type=date.fromisoformat, default=date(2025, 10, 1))
    p.add_argument('--hasta', type=date.fromisoformat, default=date(2026, 9, 30))
    p.add_argument('--semillas', nargs='*', type=int, default=[])
    p.add_argument('--salida', type=Path, required=True)
    args = p.parse_args()
    if not args.admin_url:
        p.error('Falta --admin-url o TEST_APP_ADMIN_URL')
    informe = {
        'detector': {'umbrales_mora': vars(UMBRALES_MORA), 'umbrales_cartera': vars(UMBRALES_CARTERA)},
        'desde': args.desde.isoformat(), 'hasta': args.hasta.isoformat(), 'proveedores': 'sin modelos',
        'oficial': evaluar(args.admin_url, args.kit, args.kit / 'datos/csv', args.desde, args.hasta),
        'semillas': [],
        'interpretacion': ('Replay de reglas de FIN-POL-004 y metricas.yaml sobre datos sintéticos. Encontrar al cliente '
                           'sembrado acredita ese escenario; las alertas de vencido, cupo y concentración son '
                           'incumplimientos de política, no errores, y su precisión comercial no se mide aquí. El '
                           'contraste con v_cartera_cliente acredita los saldos, no la tendencia.')}
    for semilla in args.semillas:
        with tempfile.TemporaryDirectory(prefix=f'centinela-mora-{semilla}-') as temporal:
            raiz = Path(temporal)
            entorno = {**os.environ, 'SEMILLA': str(semilla), 'SALIDA': str(raiz / 'csv'),
                       'GUARDAR_ESCENARIOS': str(raiz / 'etiquetas.json')}
            subprocess.run([sys.executable, str(args.kit.resolve() / 'generador/generar_dataset.py')],
                           env=entorno, check=True, capture_output=True, text=True)
            evaluacion = evaluar(args.admin_url, args.kit, raiz / 'csv', args.desde, args.hasta)
            etiquetas = json.loads((raiz / 'etiquetas.json').read_text(encoding='utf-8'))
        informe['semillas'].append({'semilla': semilla, **evaluacion,
                                    'escenario_sembrado': sembrado(evaluacion, etiquetas['s2_cliente'])})
        print(f'Semilla {semilla}: {informe["semillas"][-1]["escenario_sembrado"]}', file=sys.stderr)
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text(json.dumps(informe, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')
    print(f'Informe guardado en {args.salida}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
