from datetime import date
import json
import unittest

from agentes_simulacion.adaptador import AdaptadorReproduccion
from agentes_simulacion.casos import FLUJOS, detectar
from agentes_simulacion.servicio import investigar
from simulacion_operativa.decisiones import SENALES, proyectar
from simulacion_operativa.operacion import Configuracion
from simulacion_operativa.servidor import reproducir_directa


class DecisionesTest(unittest.TestCase):
    def test_guia_por_etapas_costo_hundido_y_recompra_sin_atribucion(self):
        def guia(*ruta, contexto="base"):
            return proyectar(None, None, contexto, ruta)

        inicio = guia()
        self.assertNotIn("alternativas", inicio)
        self.assertNotIn("240.000", json.dumps(inicio))
        self.assertEqual(guia("contactar")["etapa"]["rol"], "Gerencia")
        self.assertEqual(guia("contactar", "urgente")["etapa"]["rol"], "Comercial")
        puntual = guia("contactar", "urgente", "ordinaria")
        self.assertEqual(len(puntual["alternativas"]), 5)
        self.assertTrue(puntual["resultado"]["cumplida"])
        self.assertEqual([m["valor"] for m in puntual["resultado"]["indicadores"]], [20_000, 30_000, 20])
        reprogramada = guia("contactar", "traslado", "ordinaria")["resultado"]
        self.assertFalse(reprogramada["cumplida"])
        self.assertEqual(reprogramada["indicadores"][0]["valor"], 50_000)
        adverso = guia("contactar", "urgente", "especial", contexto="tension")["resultado"]
        self.assertEqual([m["valor"] for m in adverso["indicadores"]], [-30_000, 30_000, 0])
        for pasos in [("urgente",), ("observar", "contactar"), ("contactar", "urgente", "credito")]:
            with self.assertRaises(ValueError):
                guia(*pasos)

    def test_todas_las_alternativas_desde_el_corte_sin_efectos_en_dos_semillas(self):
        vistos = set()
        for semilla in (7, 31):
            datos = reproducir_directa(Configuracion(inicio=date(2026, 11, 23), semilla=semilla, dias=7))
            original = json.dumps(datos)
            fuente = AdaptadorReproduccion(datos)
            for caso in detectar(fuente):
                if caso.senal not in SENALES:
                    continue
                vistos.add(caso.flujo)
                inv = investigar(fuente, caso, "adaptativo")
                for contexto in ("base", "tension"):
                    inicial = proyectar(caso, inv, contexto, [])
                    self.assertNotIn("resultado", inicial)
                    opciones = inicial["etapa"]["opciones"]
                    for opcion in opciones:
                        salida = proyectar(caso, inv, contexto, [opcion["id"]])
                        self.assertEqual(salida["efectos"], [])
                        self.assertEqual(salida["investigacion"]["efectos"], [])
                        self.assertEqual(len(salida["alternativas"]), len(opciones))
                        resultado = salida["resultado"]
                        self.assertEqual(next(r["hitos"] for r in salida["alternativas"]
                                              if r["ruta"] == salida["ruta"]), resultado["hitos"])
                        self.assertIsInstance(resultado["cumplida"], bool)
                        valores = [m["valor"] for m in resultado["indicadores"]]
                        self.assertEqual(len(valores), 3)
                        d = caso.disparador.datos
                        if caso.flujo == "bajo-costo":
                            self.assertEqual(valores[0], d["neto_cop"] - d["cantidad"] * d["costo_unitario_cop"])
                            self.assertLess(valores[0], 0)
                        if caso.flujo == "stock":
                            self.assertLessEqual(valores[0], d["pendientes"])
                            self.assertEqual(valores[1], valores[0] * 600)
                        if caso.flujo == "mora":
                            self.assertEqual(valores[1], 0 if contexto == "base" else (d["saldo_cop"] + 1) // 2)
                        if caso.flujo == "margen":
                            self.assertEqual(valores[0], valores[2] - valores[1] * d["costo_unitario_cop"])
                        if caso.flujo == "descuentos" and opcion["id"] == "retirar":
                            self.assertEqual(valores, [0, 0, 0])
                        if caso.flujo == "fuga" and contexto == "tension":
                            self.assertEqual(valores[0], 0)
            self.assertEqual(json.dumps(datos), original)
        self.assertEqual(vistos, set(FLUJOS))

