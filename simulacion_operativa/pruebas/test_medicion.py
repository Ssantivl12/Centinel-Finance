import json
import unittest

from agentes_simulacion.casos import FLUJOS, detectar
from agentes_simulacion.evaluacion import fuente_del_ejemplo
from agentes_simulacion.medicion import _negativos, informe


class MedicionTest(unittest.TestCase):
    def test_validacion_separada_con_controles_y_orden_temporal(self):
        resultado = informe()
        corridas = resultado["corridas"]
        self.assertEqual(len({c["semilla"] for c in corridas}), 24)
        controles = [c for c in corridas if not c["incidentes"]]
        self.assertEqual(len(controles), 6)
        self.assertFalse(any(r["aplicado"] for c in controles for r in c["resultados"]))
        for fila in [resultado, *resultado["flujos"]]:
            registros = [r for c in corridas for r in c["resultados"] if r["flujo"] == fila.get("flujo", r["flujo"])]
            vp = sum(bool(r["alerta"] and r["aplicado"] and r["alerta"] >= r["aplicado"]) for r in registros)
            d = fila["incidentes"]
            self.assertEqual(d["vp"], vp)
            self.assertEqual(d["fp"] + vp, sum(bool(r["alerta"]) for r in registros))
            self.assertEqual(d["fn"] + vp, sum(bool(r["aplicado"]) for r in registros))

    def test_informe_json_mide_seis_flujos_y_conserva_la_rubrica_base(self):
        resultado = informe()
        json.dumps(resultado, ensure_ascii=False)
        self.assertEqual(resultado["secuencias"], 16)
        self.assertEqual(resultado["negativas"], 6)
        self.assertEqual([f["flujo"] for f in resultado["flujos"]], list(FLUJOS))
        self.assertEqual(resultado["deteccion"], {
            "vp": 26, "fp": 0, "fn": 0, "precision": 1.0, "sensibilidad": 1.0,
        })
        self.assertEqual((resultado["fijo"]["total"], resultado["adaptativo"]["total"]), (16, 16))
        self.assertEqual((resultado["fijo"]["aciertos"], resultado["adaptativo"]["aciertos"]), (13, 16))
        for modo in (resultado["fijo"], resultado["adaptativo"]):
            self.assertEqual(modo["llamadas_modelo"], 0)
            self.assertEqual(modo["efectos"], 0)
            self.assertEqual(modo["fuera_de_alcance"], 0)
            self.assertIsInstance(modo["p95_ms"], (int, float))

    def test_etiquetas_cubren_todos_los_disparadores_del_corpus(self):
        resultado = informe()
        self.assertFalse(any("Discrepancias de etiquetado" in limite for limite in resultado["limites"]))
        por_flujo = {fila["flujo"]: fila for fila in resultado["flujos"]}
        self.assertEqual(sum(fila["deteccion"]["vp"] for fila in por_flujo.values()), 26)
        self.assertTrue(all(fila["deteccion"]["fn"] == fila["deteccion"]["fp"] == 0
                            for fila in por_flujo.values()))

    def test_negativos_no_disparan_su_flujo_objetivo(self):
        negativos = _negativos()
        self.assertEqual({caso["flujo"] for caso in negativos}, set(FLUJOS))
        for negativo in negativos:
            with self.subTest(secuencia=negativo["id"]):
                detectados = list(detectar(fuente_del_ejemplo(negativo)))
                self.assertFalse(any(caso.flujo == negativo["flujo"] for caso in detectados), detectados)


if __name__ == "__main__":
    unittest.main()
