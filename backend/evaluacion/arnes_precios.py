"""Arnés de precisión del módulo de precios (plan, sección 10): ¿los detectores son genéricos o están
aprendidos de memoria del dataset oficial?

Para cada semilla del generador del kit:
1. genera un dataset nuevo y guarda la verdad de los escenarios (GUARDAR_ESCENARIOS);
2. inyecta un "precio mal cargado" en un SKU y una ventana al azar (el generador no lo produce; imita
   al candidato a escenario oculto) para medir también ese detector;
3. corre los detectores al 2026-09-30 y compara la Bandeja con la verdad: precisión, recall y alertas
   de más (sobreajuste al ruido = falsas alarmas; subajuste = escenarios que no ve);
4. mide en qué día simulado aparece cada escenario y que no haya alertas en un periodo tranquilo.

Uso desde backend/ (tarda ~20 s por semilla):
    uv run python -m evaluacion.arnes_precios --semillas 7 11 23 42 101
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from contratos.alerta import Bandeja  # noqa: E402
from precios import config, detectores  # noqa: E402
from precios.consultas import Registro  # noqa: E402
from precios.fuente import FuenteDuckDB  # noqa: E402

KIT = Path(os.environ.get("KIT_DIR", RAIZ.parent / "data" / "Kit_Equipos"))
CORTE = date(2026, 9, 30)


def generar(semilla: int, destino: Path) -> dict:
    csv = destino / "datos" / "csv"
    escenarios = destino / "escenarios.json"
    if not escenarios.exists():
        csv.mkdir(parents=True, exist_ok=True)
        entorno = {**os.environ, "SEMILLA": str(semilla), "SALIDA": str(csv), "GUARDAR_ESCENARIOS": str(escenarios)}
        generador = KIT / "generador" / "generar_dataset.py"
        if not generador.exists():
            raise FileNotFoundError(f"No está el generador del kit en {generador}")
        comando = (["uv", "run", "--no-project", "--with", "pandas<3", "--with", "numpy", "python", str(generador)]
                   if shutil.which("uv") else [sys.executable, str(generador)])
        subprocess.run(comando, env=entorno, check=True, capture_output=True)
        for ref in ("ref_topes_descuento.csv", "ref_margen_minimo_linea.csv"):
            shutil.copy(KIT / "datos" / "csv" / ref, csv / ref)
        inyectar_precio_mal_cargado(semilla, csv, escenarios)
    return json.loads(escenarios.read_text(encoding="utf-8"))


def inyectar_precio_mal_cargado(semilla: int, csv: Path, escenarios: Path) -> None:
    import pandas as pd

    rnd = random.Random(semilla * 7919)
    det = pd.read_csv(csv / "pedidos_detalle.csv")
    ped = pd.read_csv(csv / "pedidos.csv", usecols=["pedido_id", "fecha"])
    det = det.merge(ped, on="pedido_id")
    inicio = date(2026, 8, 1) + timedelta(days=rnd.randint(0, 40))
    fin = inicio + timedelta(days=13)
    candidatos = det[(det.fecha >= inicio.isoformat()) & (det.fecha <= fin.isoformat())].sku.value_counts()
    sku = rnd.choice(list(candidatos[candidatos >= 15].index))
    factor = round(rnd.uniform(0.55, 0.8), 3)
    m = (det.sku == sku) & (det.fecha >= inicio.isoformat()) & (det.fecha <= fin.isoformat())
    det.loc[m, "precio_unitario"] = (det.loc[m, "precio_lista"] * factor).round(0)
    det.loc[m, "valor_neto"] = (det.loc[m, "cantidad"] * det.loc[m, "precio_unitario"] * (1 - det.loc[m, "descuento_pct"] / 100)).round(0)
    det.drop(columns=["fecha"]).to_csv(csv / "pedidos_detalle.csv", index=False)
    datos = json.loads(escenarios.read_text(encoding="utf-8"))
    datos["precio_mal_cargado"] = {"sku": sku, "desde": inicio.isoformat(), "hasta": fin.isoformat(),
                                   "factor": factor, "lineas": int(m.sum())}
    escenarios.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")


def primer_dia(reg: Registro, detector, clave: str, desde: date, dias: int = 21) -> date | None:
    for i in range(dias):
        d = desde + timedelta(days=i)
        if any(a.clave_causa == clave and a.bandeja == Bandeja.bandeja for a in detector(reg, d)):
            return d
    return None


def evaluar(semilla: int, carpeta: Path) -> dict:
    v = generar(semilla, carpeta)
    reg = Registro(FuenteDuckDB(carpeta))
    pm = v["precio_mal_cargado"]
    verdad = {f"proveedor:{v['s1_proveedor']}": (detectores.alza_costo_proveedor, date.fromisoformat(v["s1_fecha"])),
              f"vendedor:{v['s4_vendedor']}": (detectores.descuentos_vendedor, date.fromisoformat(v["s4_desde"])),
              f"sku:{pm['sku']}:precio": (detectores.precio_vs_lista, date.fromisoformat(pm["desde"]))}
    alertas = detectores.detectar(reg, CORTE)
    bandeja = {a.clave_causa for a in alertas if a.bandeja == Bandeja.bandeja}
    tp, fp, fn = bandeja & verdad.keys(), bandeja - verdad.keys(), verdad.keys() - bandeja
    tranquilo = min(d for _, d in verdad.values()) - timedelta(days=7)
    falsas_tranquilo = sorted(a.clave_causa for a in detectores.detectar(reg, tranquilo) if a.bandeja == Bandeja.bandeja)
    retraso = {}
    for clave, (detector, desde) in verdad.items():
        d = primer_dia(reg, detector, clave, desde)
        retraso[clave] = (d - desde).days if d else None
    return {"semilla": semilla, "verdaderos": sorted(tp), "falsos_positivos": sorted(fp), "no_detectados": sorted(fn),
            "digest": sum(1 for a in alertas if a.bandeja == Bandeja.digest),
            "dias_hasta_detectar": retraso, "dia_tranquilo": tranquilo.isoformat(),
            "falsas_en_periodo_tranquilo": falsas_tranquilo}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--semillas", type=int, nargs="+", default=[7, 11, 23, 42, 101])
    ap.add_argument("--carpeta", default=str(RAIZ.parent / "data" / "evaluacion"))
    ap.add_argument("--precision-minima", type=float, default=0.9)
    args = ap.parse_args(argv)
    resultados = [evaluar(s, Path(args.carpeta) / f"semilla_{s}") for s in args.semillas]
    tp = sum(len(r["verdaderos"]) for r in resultados)
    fp = sum(len(r["falsos_positivos"]) + len(r["falsas_en_periodo_tranquilo"]) for r in resultados)
    fn = sum(len(r["no_detectados"]) for r in resultados)
    precision, recall = tp / max(tp + fp, 1), tp / max(tp + fn, 1)
    print(f"{'semilla':>8} {'detectados':>11} {'falsos':>7} {'perdidos':>9} {'digest':>7}  días hasta detectar")
    for r in resultados:
        print(f"{r['semilla']:>8} {len(r['verdaderos']):>11} {len(r['falsos_positivos']) + len(r['falsas_en_periodo_tranquilo']):>7} "
              f"{len(r['no_detectados']):>9} {r['digest']:>7}  {r['dias_hasta_detectar']}")
    print(f"\nPrecisión {precision:.0%} · recall {recall:.0%} · umbrales de política sin ajustar al dataset "
          f"(alza > {config.UMBRAL_ALZA_COSTO:.0%}, {config.SEMANAS_CONSECUTIVAS_SANCION} semanas)")
    reporte = Path(args.carpeta) / "reporte_precios.json"
    reporte.write_text(json.dumps({"precision": precision, "recall": recall, "semillas": resultados},
                                  ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Reporte: {reporte}")
    return 0 if recall == 1 and precision >= args.precision_minima else 1


if __name__ == "__main__":
    sys.exit(main())
