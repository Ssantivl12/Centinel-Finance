"""Compara la revisión fija y la investigación adaptativa en casos versionados."""

import argparse
from datetime import datetime, timedelta
import json
from math import ceil
from pathlib import Path

from .adaptador import AdaptadorReproduccion
from .casos import detectar
from .servicio import LIMITE_CONSULTAS, investigar


DATASET = Path(__file__).with_name("casos_evaluacion_v1.json")
CORTE = datetime.fromisoformat("2026-11-23T00:00:00-05:00")


def escenarios(ruta=DATASET):
    return json.loads(ruta.read_text(encoding="utf-8"))


def fuente_del_ejemplo(ejemplo):
    eventos = []
    for i, (tipo, entidad, fuente, datos) in enumerate(ejemplo["eventos"], start=1):
        disponible = CORTE + timedelta(days=2)
        ocurrio = CORTE - timedelta(minutes=i - 1) if tipo == "solicitud_recibida" else disponible
        eventos.append({"id_evento": str(i), "tipo": tipo, "entidad_id": entidad, "fuente": fuente,
                        "ocurrio_en": ocurrio.isoformat(), "conocido_en": disponible.isoformat(),
                        "disponible_en": disponible.isoformat(), "datos": datos})
    return AdaptadorReproduccion({
        "historial_solicitudes": {cliente: [(CORTE - timedelta(days=d)).isoformat() for d in dias]
                                 for cliente, dias in ejemplo.get("historial", {}).items()},
        "eventos": eventos,
    })


def comparar(ejemplos, repeticiones):
    informe = {}
    for modo in ("fijo", "adaptativo"):
        total = aciertos = consultas = llamadas_modelo = 0
        tiempos, incumplimientos, discrepancias = [], [], []
        for ejemplo in ejemplos:
            fuente = fuente_del_ejemplo(ejemplo)
            casos = {(caso.flujo, caso.senal, caso.entidad): caso for caso in detectar(fuente)}
            for flujo, senal, entidad, esperado, requeridos, excluidos in ejemplo["esperado"]:
                total += repeticiones
                caso = casos.get((flujo, senal, entidad))
                contexto = f"{ejemplo['id']}/{senal}/{entidad}"
                if caso is None:
                    incumplimientos.append(f"{contexto}: falta el caso")
                    continue
                for _ in range(repeticiones):
                    resultado = investigar(fuente, caso, modo)
                    evidencia = {hecho["id"] for hecho in resultado["hechos"]}
                    medicion = resultado["medicion"]
                    tiempos.append(medicion["ms"])
                    consultas += medicion["consultas"]
                    llamadas_modelo += medicion["llamadas_modelo"]
                    estado = ("requiere_revision" if flujo == "bajo-costo" else
                              "causa_abierta" if flujo == "fuga" else "requiere_decision")
                    if (resultado["efectos"] or medicion["consultas"] > LIMITE_CONSULTAS
                            or evidencia.intersection(map(str, excluidos)) or resultado["estado"] != estado):
                        incumplimientos.append(contexto)
                    if esperado == resultado["resultado"] and set(map(str, requeridos)) <= evidencia:
                        aciertos += 1
                    else:
                        discrepancias.append(contexto)
        tiempos.sort()
        informe[modo] = {
            "resultado_y_evidencia_esperados": aciertos, "corridas": total, "consultas": consultas,
            "llamadas_modelo": llamadas_modelo, "p95_ms": round(tiempos[ceil(.95 * len(tiempos)) - 1], 3) if tiempos else None,
            "incumplimientos": sorted(set(incumplimientos)), "discrepancias": sorted(set(discrepancias)),
        }
    return informe


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--repeticiones", type=int, default=3)
    cli.add_argument("--dataset", type=Path, default=DATASET)
    args = cli.parse_args()
    if args.repeticiones < 1:
        cli.error("--repeticiones debe ser al menos 1")
    informe = comparar(escenarios(args.dataset), args.repeticiones)
    print(json.dumps({"dataset": args.dataset.name, "repeticiones": args.repeticiones, "variantes": informe},
                     ensure_ascii=False, indent=2))
    adaptativo = informe["adaptativo"]
    return int(not adaptativo["corridas"] or any(modo["incumplimientos"] for modo in informe.values())
               or bool(adaptativo["discrepancias"]))


if __name__ == "__main__":
    raise SystemExit(main())
