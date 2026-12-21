"""Valida políticas, genera embeddings locales e indexa/consulta pgvector."""
import argparse
import json
import os
from datetime import date
from pathlib import Path

from conocimiento.catalogo import DIRECTORIO_DEFAULT, MODULOS, cargar_catalogo, seleccionar
from conocimiento.embeddings import (ARTEFACTO_DEFAULT, ArtefactoEmbeddings, EmbeddingsLocales,
                                     VectorizacionNoDisponible, preparar)
from conocimiento.vectorial import IndiceNoDisponible, buscar_configurado, indexar_configurado


def migrar():
    import psycopg
    url = os.getenv('MIGRATION_DATABASE_URL')
    if not url:
        raise IndiceNoDisponible('Configure MIGRATION_DATABASE_URL para crear el esquema vectorial')
    archivo = Path(__file__).resolve().parents[2] / 'infra/db/08_politicas_vector.sql'
    try:
        with psycopg.connect(url, connect_timeout=3) as conexion:
            conexion.execute(archivo.read_text(encoding='utf-8'))
    except psycopg.Error as exc:
        raise IndiceNoDisponible('No se pudo migrar. Revise conexión, extensión pgvector y permisos DDL.') from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('comando', choices=['validar', 'exportar', 'preparar-vectores', 'indexar', 'buscar', 'migrar'])
    parser.add_argument('--directorio', type=Path)
    parser.add_argument('--corte', type=date.fromisoformat)
    parser.add_argument('--modulo', choices=MODULOS)
    parser.add_argument('--salida', type=Path)
    parser.add_argument('--entrada', type=Path, default=ARTEFACTO_DEFAULT)
    parser.add_argument('--consulta')
    parser.add_argument('--limite', type=int, default=8)
    parser.add_argument('--similitud-minima', type=float, default=0.0)
    parser.add_argument('--forzar', action='store_true', help='Regenerar todos los vectores sin reutilizar el artefacto')
    args = parser.parse_args()
    try:
        if args.directorio:
            os.environ['POLITICAS_DIR'] = str(args.directorio.resolve())
        if args.comando == 'migrar':
            migrar()
            print('Esquema e índices pgvector preparados.')
            return
        if args.comando == 'indexar':
            cambio = indexar_configurado(ArtefactoEmbeddings.cargar(args.entrada))
            print('Índice actualizado.' if cambio else 'Índice ya actualizado; sin cambios.')
            return
        if args.comando == 'buscar':
            if not args.modulo or not args.corte or not args.consulta:
                parser.error('buscar requiere --modulo, --corte y --consulta')
            resultado = buscar_configurado(modulo=args.modulo, corte=args.corte, consulta=args.consulta,
                                            limite=args.limite, similitud_minima=args.similitud_minima)
            print(resultado.model_dump_json(indent=2))
            return
        fragmentos = cargar_catalogo(args.directorio)
        if args.comando == 'preparar-vectores':
            salida = args.salida or ARTEFACTO_DEFAULT
            origen = Path(os.getenv('POLITICAS_DIR') or DIRECTORIO_DEFAULT).resolve()
            if salida.resolve().is_relative_to(origen):
                raise ValueError('La salida debe estar fuera del directorio de políticas originales')
            anterior = ArtefactoEmbeddings.cargar(salida) if salida.exists() and not args.forzar else None
            print('Preparando embeddings locales; la primera ejecución descarga el modelo...', flush=True)
            artefacto, nuevos = preparar(fragmentos, EmbeddingsLocales(descargar=True), anterior)
            artefacto.guardar(salida)
            print(json.dumps({'fragmentos': len(artefacto.registros), 'generados': nuevos,
                              'reutilizados': len(artefacto.registros) - nuevos,
                              'dimensiones': artefacto.dimensiones, 'salida': str(salida.resolve())}, indent=2))
            return
        if args.comando == 'validar':
            print(json.dumps({'fragmentos': len(fragmentos), 'por_documento': {
                c: sum(f.codigo == c for f in fragmentos) for c in sorted({f.codigo for f in fragmentos})
            }}, ensure_ascii=False, indent=2))
        else:
            if not args.corte or not args.modulo or not args.salida:
                parser.error('exportar requiere --corte, --modulo y --salida')
            filas = seleccionar(fragmentos, args.modulo, args.corte)
            if not filas:
                raise ValueError(f'No hay políticas de {args.modulo} vigentes al {args.corte}')
            origen = Path(args.directorio) if args.directorio else None
            origen = (origen or Path(os.getenv('POLITICAS_DIR') or DIRECTORIO_DEFAULT)).resolve()
            if args.salida.resolve().is_relative_to(origen):
                raise ValueError('La salida debe estar fuera del directorio de políticas originales')
            args.salida.parent.mkdir(parents=True, exist_ok=True)
            args.salida.write_text(''.join(f.model_dump_json() + '\n' for f in filas), encoding='utf-8')
            print(f'{len(filas)} fragmentos exportados a {args.salida.resolve()} (sin embeddings)')
    except (OSError, ValueError, VectorizacionNoDisponible, IndiceNoDisponible) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
