from dataclasses import replace
from datetime import datetime, timedelta
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from simulacion_operativa.enrutador import FORMATO_LOTE, Ritmo, enrutar, leer_lago
from simulacion_operativa.operacion import COLOMBIA, Evento


class EnrutadorTest(unittest.TestCase):
    def test_lote_no_disponible_antes_del_corte_y_deduplica_reintentos(self):
        inicio = datetime(2026, 11, 23, 23, 59, tzinfo=COLOMBIA)
        hora = inicio.isoformat()
        evento = Evento("caso-1", "pago_verificado", "FAC-01", "cartera", hora, hora, {"saldo_cop": 0})
        with TemporaryDirectory() as tmp:
            carpeta = Path(tmp) / "caso"
            directo = list(enrutar([evento], Ritmo(inicio, 0)))

            def publicar(hecho):
                list(enrutar([hecho], Ritmo(inicio, 0), carpeta=carpeta, minutos_lote=5, retraso=7))

            publicar(evento)
            publicar(evento)
            self.assertEqual(len(list(carpeta.glob("*.jsonl"))), 1)
            (carpeta / "archivo-incompleto.part").write_text("{", encoding="utf-8")
            disponible = inicio + timedelta(minutes=8)
            self.assertEqual(list(leer_lago(carpeta, disponible - timedelta(seconds=1))), [])
            atrasado, = leer_lago(carpeta, disponible)
            self.assertEqual(atrasado, {**directo[0], "disponible_en": disponible.isoformat()})
            with self.assertRaisesRegex(ValueError, "otra versión"):
                publicar(replace(evento, datos={"saldo_cop": 1}))

            siguiente = disponible + timedelta(minutes=5)
            copia = carpeta / f"{siguiente.strftime(FORMATO_LOTE)}.jsonl"
            copia.write_text(json.dumps({**atrasado, "disponible_en": siguiente.isoformat()}) + "\n", encoding="utf-8")
            self.assertEqual(list(leer_lago(carpeta)), [atrasado])

    def test_cli_publica_reproduce_y_reanuda_la_misma_corrida(self):
        with TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            lago = raiz / "lago"
            privado = raiz / "evaluacion.json"

            def cli(*args, ok=True):
                resultado = subprocess.run(
                    [sys.executable, "-m", "simulacion_operativa", *args],
                    check=ok, capture_output=True, text=True,
                )
                return resultado

            generar = ("generar", "--inicio", "2026-11-23", "--dias", "1", "--historial", "0", "--corrida", "caso")
            en_lotes = ("--via", "lago", "--lago", str(lago), "--minutos-lote", "30")
            cli(*generar, *en_lotes, "--evaluacion", str(privado))
            # Un productor reiniciado recupera su semilla privada y repone los lotes faltantes.
            lotes = sorted((lago / "caso").glob("*.jsonl"))
            lotes[-1].unlink()
            cli(*generar, *en_lotes, "--evaluacion", str(privado))
            self.assertEqual(lotes, sorted((lago / "caso").glob("*.jsonl")))
            evaluacion = json.loads(privado.read_text(encoding="utf-8"))
            semilla = str(evaluacion["configuracion"]["semilla"])
            directo = cli(*generar, "--semilla", semilla).stdout.splitlines()
            lotes = cli("leer", "--lago", str(lago), "--corrida", "caso").stdout.splitlines()
            self.assertGreater(len(directo), 25)

            def hechos(lineas):
                return [
                    {campo: dato for campo, dato in json.loads(linea).items() if campo != "disponible_en"}
                    for linea in lineas
                ]

            self.assertEqual(hechos(directo), hechos(lotes))
            self.assertFalse(list(lago.rglob("*.json")))
            self.assertNotIn('"semilla"', "\n".join(lotes))
            conflicto = cli(*generar, *en_lotes, "--semilla", str(int(semilla) + 1), ok=False)
            self.assertEqual(conflicto.returncode, 2)
            self.assertIn("otra versión", conflicto.stderr)
