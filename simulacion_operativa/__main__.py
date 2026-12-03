"""Entrada de línea de comandos de la simulación operativa."""

import argparse
from dataclasses import asdict
from datetime import date, datetime
import json
import math
import os
from pathlib import Path
import secrets
import sys
from uuid import uuid4

from .enrutador import Ritmo, carpeta_corrida, enrutar, json_linea, leer_lago, publicar_archivo
from .operacion import VERSION_GENERADOR, Configuracion, Operacion


def _emitir(eventos):
    for evento in eventos:
        sys.stdout.write(json_linea(evento))
        sys.stdout.flush()


def _generar(args):
    if args.velocidad < 0 or not math.isfinite(args.velocidad):
        raise ValueError("La velocidad debe ser un número finito no negativo")
    if (args.via == "lago") != (args.lago is not None):
        raise ValueError("Indique --lago solo para la vía lago")
    corrida = args.corrida or uuid4().hex
    lago = args.lago.resolve() if args.lago else None
    carpeta = carpeta_corrida(lago or Path("."), corrida)
    estado = lago.with_name(f".{lago.name}-productor") / f"{corrida}.json" if lago else None
    if lago and args.evaluacion and args.evaluacion.resolve().is_relative_to(lago):
        raise ValueError("El registro de evaluación debe quedar fuera del lago público")
    if args.evaluacion and estado and args.evaluacion.resolve() == estado.resolve():
        raise ValueError("La evaluación y el estado del productor requieren rutas distintas")
    semilla = args.semilla
    if semilla is None and estado is not None and estado.exists():
        semilla = json.loads(estado.read_text(encoding="utf-8"))["configuracion"]["semilla"]
    if semilla is None:
        semilla = secrets.randbits(64)
    config = Configuracion(
        inicio=args.inicio, dias=args.dias, historial=args.historial, semilla=semilla,
        perfil=args.perfil, intensidad=args.intensidad, duracion=args.duracion,
        crecimiento_semanal=args.crecimiento_semanal, incidentes=not args.sin_incidentes,
    )
    operacion = Operacion(config, corrida)
    if estado is not None:
        if not 1 <= args.minutos_lote <= 1440 or args.retraso_minutos < 0:
            raise ValueError("El lote debe durar entre 1 y 1440 minutos y el retraso ser no negativo")
        publicar_archivo(estado, json_linea({
            "version_generador": VERSION_GENERADOR,
            "configuracion": {**asdict(config), "inicio": config.inicio.isoformat()},
            "minutos_lote": args.minutos_lote,
            "retraso": args.retraso_minutos,
        }))
    ritmo = Ritmo(operacion.inicio, args.velocidad)
    _emitir(enrutar(
        operacion.eventos(), ritmo, carpeta=carpeta if args.lago else None,
        minutos_lote=args.minutos_lote, retraso=args.retraso_minutos,
    ))
    if args.evaluacion:
        publicar_archivo(args.evaluacion, json_linea(operacion.evaluacion()))
    return corrida


def main():
    cli = argparse.ArgumentParser(description="Simula una distribuidora y entrega hechos operativos sintéticos")
    acciones = cli.add_subparsers(dest="accion", required=True)
    generar = acciones.add_parser("generar", help="Corre el reloj virtual y genera los hechos")
    generar.add_argument("--inicio", required=True, type=date.fromisoformat, help="Primer día observado en Colombia")
    generar.add_argument("--dias", type=int, default=7)
    generar.add_argument("--historial", type=int, default=56, help="Días de actividad sintética previos a la observación")
    generar.add_argument("--perfil", choices=("habitual", "campana"), default="habitual")
    generar.add_argument("--crecimiento-semanal", type=float, default=0.03)
    generar.add_argument("--intensidad", type=float, default=1.0)
    generar.add_argument("--duracion", type=float, default=1.0)
    generar.add_argument("--sin-incidentes", action="store_true")
    generar.add_argument("--semilla", type=int, help="Por defecto se sortea y solo queda en la evaluación privada")
    generar.add_argument("--corrida", help="Identidad de la corrida; por defecto se genera")
    generar.add_argument("--via", choices=("directa", "lago"), default="directa")
    generar.add_argument("--lago", type=Path)
    generar.add_argument("--minutos-lote", type=int, default=5)
    generar.add_argument("--retraso-minutos", type=int, default=0)
    generar.add_argument("--velocidad", type=float, default=0, help="Segundos virtuales por segundo real; 0 no espera")
    generar.add_argument("--evaluacion", type=Path, help="Archivo privado de la semilla y los incidentes")
    leer = acciones.add_parser("leer", help="Reproduce los lotes publicados como una secuencia JSONL")
    leer.add_argument("--lago", required=True, type=Path)
    leer.add_argument("--corrida", required=True)
    leer.add_argument("--hasta", type=datetime.fromisoformat, help="Corte de disponibilidad ISO 8601 con zona")
    args = cli.parse_args()
    try:
        if args.accion == "generar":
            corrida = _generar(args)
            print(f"Corrida {corrida} completada", file=sys.stderr)
        else:
            _emitir(leer_lago(carpeta_corrida(args.lago, args.corrida), args.hasta))
    except BrokenPipeError:
        with open(os.devnull, "w") as salida:
            os.dup2(salida.fileno(), sys.stdout.fileno())
        return 0
    except (ValueError, OSError, KeyError, OverflowError) as error:
        cli.exit(2, f"Error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
