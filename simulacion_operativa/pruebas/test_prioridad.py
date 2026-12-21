import unittest
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from agentes_simulacion.adaptador import AdaptadorReproduccion
from agentes_simulacion.casos import detectar
from agentes_simulacion.contratos import Hecho
from agentes_simulacion.medicion import informe
from agentes_simulacion.prioridad import priorizar
from agentes_simulacion.servicio import catalogo
from agentes_simulacion.validacion import contrastar_importes
from simulacion_operativa.servidor import Configuracion, reproducir_directa


def fuente_eventos(*filas):
    hechos = []
    for orden, (hora, tipo, entidad, datos) in enumerate(filas):
        fecha = datetime.fromisoformat("2026-11-23T00:00:00-05:00") + timedelta(hours=hora)
        hechos.append(Hecho(str(orden), tipo, entidad, "prueba", fecha, fecha, fecha, orden, datos))
    return SimpleNamespace(hechos=hechos, historial={})


class PrioridadTest(unittest.TestCase):
    def test_aviso_anterior_al_corte_detiene_escalado_sin_borrar_la_alerta(self):
        fuente = fuente_eventos(
            (1, "factura_vencida", "A", {"cliente": "C1"}),
            (1, "factura_vencida", "B", {"cliente": "C2"}),
            (24, "corte_operativo", "d1", {}),
            (36, "pago_informado", "A", {}),
            (48, "corte_operativo", "d2", {}),
            (48, "pago_verificado", "B", {"cliente": "C2"}),
        )
        casos = list(detectar(fuente))
        self.assertEqual(len(casos), 3)
        self.assertEqual(priorizar(fuente, casos), {casos[1].id: fuente.hechos[4]})
        fuente.hechos = fuente.hechos[:4]
        self.assertEqual(priorizar(fuente, detectar(fuente)), {})

    def test_catalogo_incluye_todos_los_hechos_y_separa_la_prioridad_posterior(self):
        fuente = AdaptadorReproduccion(reproducir_directa(Configuracion(date(2026, 11, 23))))
        fichas = [c for f in catalogo(fuente, "adaptativo")["flujos"] for c in f["casos"]]
        self.assertCountEqual([c.id for c in detectar(fuente)], [f["id"] for f in fichas])
        self.assertGreater(sum(f["senal"] == "enviada" for f in fichas), 12)
        for ficha in fichas:
            if "prioridad" in ficha:
                self.assertGreaterEqual(datetime.fromisoformat(ficha["prioridad"]["fecha"]),
                                        datetime.fromisoformat(ficha["corte"]))

    def test_sql_recalcula_desde_precio_en_vez_de_confiar_en_el_neto(self):
        datos = {"precio_unitario_cop": 1001, "cantidad": 3, "descuento_pct": 10,
                 "costo_unitario_cop": 1000, "neto_cop": 2702, "total_cop": 3215}
        fuente = fuente_eventos((1, "venta_facturada", "F", datos))
        calculos = [("0", "bajo-costo", -298)]
        self.assertEqual(contrastar_importes(fuente, calculos)["bajo-costo"]["diferencias"], 0)
        datos["neto_cop"] += 1
        self.assertEqual(contrastar_importes(fuente, calculos)["bajo-costo"]["diferencias"], 1)

    def test_ampliacion_y_reserva_sin_reutilizar_semillas(self):
        base, reserva = informe(), informe("reserva")
        self.assertEqual(base["incidentes"], dict(vp=73, fp=401, fn=19, precision=73 / 474, sensibilidad=73 / 92))
        self.assertEqual(base["diagnosticos"]["adaptativo"]["total"], 42)
        self.assertEqual(base["diagnosticos"]["adaptativo"]["aciertos"], 42)
        self.assertEqual(base["diagnosticos"]["adaptativo"]["fuera_de_alcance"], 0)
        self.assertTrue(all(f["diagnosticos"]["adaptativo"]["total"] > f["adaptativo"]["total"]
                            for f in base["flujos"]))
        self.assertEqual(len(reserva["corridas"]), 48)
        self.assertTrue({c["semilla"] for c in base["corridas"]}.isdisjoint(c["semilla"] for c in reserva["corridas"]))
        for muestra in (base, reserva):
            a, p = muestra["incidentes"], muestra["prioridades"]
            self.assertEqual(a["vp"] + a["fn"], p["vp"] + p["fn"])
            self.assertLess(p["fp"], a["fp"])
            self.assertGreater(muestra["revisiones"]["importes"], 0)
            self.assertEqual(muestra["revisiones"]["diferencias"], 0)
            self.assertEqual(muestra["revisiones"]["incumplimientos"], 0)
            for c in muestra["corridas"]:
                for r in c["resultados"]:
                    if r["prioridad"]:
                        self.assertGreaterEqual(datetime.fromisoformat(r["prioridad"]), datetime.fromisoformat(r["alerta"]))

    def test_origenes_se_pueden_reabrir_desde_las_dos_muestras(self):
        for nombre in ("base", "reserva"):
            for semana in informe(nombre)["corridas"][::18]:
                config = Configuracion(date.fromisoformat(semana["inicio"]), semilla=semana["semilla"],
                                       perfil=semana["perfil"], intensidad=semana["intensidad"],
                                       incidentes=semana["incidentes"])
                fuente = AdaptadorReproduccion(reproducir_directa(config))
                casos = {c.id: c.disparador.disponible.isoformat() for c in detectar(fuente)}
                for fila in semana["resultados"]:
                    if fila["alerta"]:
                        self.assertEqual(casos[fila["origen"]], fila["alerta"])
                    else:
                        self.assertIsNone(fila["origen"])

