"""Prueba sintética y aislada del Analista. No lee fuentes del negocio ni ejecuta acciones."""
import argparse
import json
import subprocess
import tempfile
import time
from datetime import date, datetime, timezone
from pathlib import Path

from agentes.gpt import ClienteGPT, formato
from agentes.roles import AnalisisLLM, SISTEMA_ANALISTA, _consultas
from agentes.verificador import verificar_analisis
from contratos.consulta import ConsultaRegistrada


def evaluar(via, modelo):
    q = ConsultaRegistrada(query_id="Q-prueba", nombre="estado_cartera",
        parametros={"cliente_id": "C0001"}, fecha_corte=date(2026, 3, 8),
        columnas=["cliente_id", "saldo_vencido_cop"], filas=[["C0001", 90000]],
        sql_hash="ejemplo", ejecutada_en=datetime.now(timezone.utc))
    texto = ("Ejercicio sintético. Responde únicamente con el análisis JSON sin usar herramientas. "
             "Cita el saldo vencido exacto en COP en una sola afirmación. "
             "No hay información del motivo del atraso. " + _consultas([q]))
    inicio = time.monotonic()
    uso = []
    if via == "codex":
        with tempfile.TemporaryDirectory() as base:
            carpeta = Path(base)
            (carpeta / "schema.json").write_text(json.dumps(formato(AnalisisLLM)["schema"]), encoding="utf8")
            subprocess.run(["codex", "exec", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check",
                            "--sandbox", "read-only", "--model", modelo, "--output-schema", "schema.json",
                            "-o", "salida.json", "-"], input=(SISTEMA_ANALISTA + "\n" + texto).encode(),
                           cwd=base, timeout=120, check=True, stdout=subprocess.DEVNULL)
            resultado = AnalisisLLM.model_validate_json((carpeta / "salida.json").read_bytes())
    else:
        respuesta = ClienteGPT(registrar_uso=uso.append).estructurado(modelo="analista", sistema=SISTEMA_ANALISTA,
            mensajes=[{"role": "user", "content": texto}], esquema=AnalisisLLM)
        modelo, resultado = respuesta.modelo, respuesta.datos
    cifras, fallas = verificar_analisis(resultado.model_dump(mode="json"), {q.query_id: q}, [], estricto=True)
    if resultado.causa.estado != "desconocida" or not any(
            a.query_id == q.query_id and a.valores == [90000] for a in resultado.afirmaciones):
        fallas.append("Falta el saldo respaldado o se atribuyó una causa.")
    return dict(via=via, modelo=modelo, caso="saldo_sin_causa", segundos=round(time.monotonic()-inicio, 2),
                uso_api=uso, cifras=cifras, fallas=fallas)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--via", choices=["codex", "api"], required=True)
    cli.add_argument("--modelo-codex")
    args = cli.parse_args()
    if args.via == "codex" and not args.modelo_codex:
        cli.error("Indique --modelo-codex con un modelo disponible en la cuenta")
    reporte = evaluar(args.via, args.modelo_codex)
    print(json.dumps(reporte, ensure_ascii=False))
    raise SystemExit(bool(reporte["fallas"]))
