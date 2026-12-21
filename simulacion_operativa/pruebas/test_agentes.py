from dataclasses import replace
from datetime import date
from functools import partial
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from agentes_simulacion.adaptador import AdaptadorReproduccion
from agentes_simulacion.casos import FLUJOS, detectar
from agentes_simulacion.evaluacion import comparar, escenarios, fuente_del_ejemplo
from agentes_simulacion.servicio import investigar
from simulacion_operativa.enrutador import Ritmo, enrutar
from simulacion_operativa.operacion import Configuracion, Operacion
from simulacion_operativa.servidor import ServidorSimulacion, reproducir_directa


class ServidorSinLog(ServidorSimulacion):
    def log_message(self, format, *args):
        pass


class AgentesTest(unittest.TestCase):
    def iniciar_servidor(self, **opciones):
        instancia = ThreadingHTTPServer(("127.0.0.1", 0), partial(ServidorSinLog, **opciones))
        instancia.daemon_threads = False
        hilo = Thread(target=instancia.serve_forever, kwargs={"poll_interval": .01})
        hilo.start()
        self.addCleanup(instancia.server_close)
        self.addCleanup(hilo.join)
        self.addCleanup(instancia.shutdown)
        return f"http://127.0.0.1:{instancia.server_port}"

    def get(self, base, ruta, timeout=4, **params):
        try:
            respuesta = urlopen(f"{base}{ruta}?{urlencode(params)}", timeout=timeout)
        except HTTPError as error:
            respuesta = error
        with respuesta:
            return respuesta.status, json.load(respuesta)

    def test_corpus_sintetico_mide_el_aporte_y_conserva_los_limites_de_ambas_variantes(self):
        informe = comparar(escenarios(), 3)
        for variante in informe.values():
            self.assertEqual(variante["incumplimientos"], [])
            self.assertEqual(variante["llamadas_modelo"], 0)
        fijo, adaptativo = informe["fijo"], informe["adaptativo"]
        self.assertEqual(adaptativo["resultado_y_evidencia_esperados"], adaptativo["corridas"])
        self.assertGreater(adaptativo["resultado_y_evidencia_esperados"], fijo["resultado_y_evidencia_esperados"])

    def test_rechaza_otra_entidad_e_informa_fallo_recuperable(self):
        ejemplo = next(e for e in escenarios() if e["id"] == "pausa-con-bloqueo-financiero-y-stock-de-otro-cliente")
        for modo_fallo in ("otra_entidad", "fuente_caida", "hecho_alterado"):
            with self.subTest(modo_fallo):
                fuente = fuente_del_ejemplo(ejemplo)
                caso = next(c for c in detectar(fuente) if c.flujo == "fuga")

                normal = investigar(fuente, caso, "adaptativo")
                self.assertEqual(normal["huella_informe"], investigar(fuente, caso, "adaptativo")["huella_informe"])

                def consultar(consulta, orden):
                    if modo_fallo == "fuente_caida":
                        raise OSError("dependencia no disponible")
                    if modo_fallo == "otra_entidad":
                        return (fuente.hechos[2],)
                    return (replace(fuente.hechos[3], entidad="C-02"),)

                fuente.consultar = consultar
                resultado = investigar(fuente, caso, "adaptativo")
                self.assertEqual(normal["id"], resultado["id"])
                self.assertNotEqual(normal["huella_informe"], resultado["huella_informe"])
                self.assertEqual(resultado["estado"], "respaldo")
                self.assertEqual(resultado["resultado"], "causa_abierta")
                self.assertEqual(resultado["efectos"], [])
                self.assertEqual([h["id"] for h in resultado["hechos"]], ["5"])
                self.assertEqual(resultado["traza"][1]["resultado"], "no_verificable")

    def test_venta_bajo_costo_es_una_revision_con_monto_calculado(self):
        ejemplo = next(e for e in escenarios() if e["id"] == "cotizacion-facturada-con-perdida-y-cambio-de-costo")
        fuente = fuente_del_ejemplo(ejemplo)
        caso = next(c for c in detectar(fuente) if c.flujo == "bajo-costo")
        resultado = investigar(fuente, caso, "adaptativo")
        self.assertEqual(resultado["metricas"], {"resultado_cop": -50})
        self.assertEqual(resultado["estado"], "requiere_revision")
        self.assertEqual(resultado["autoridad"], "Gerencia")
        self.assertEqual(resultado["medicion"]["consultas"], 0)

    def test_recorridos_generados_de_reserva_conservan_corte_y_datos(self):
        vistos = set()
        for semilla, perfil in ((31, "habitual"), (44, "campana")):
            datos = reproducir_directa(Configuracion(inicio=date(2026, 11, 23), dias=31,
                                                       semilla=semilla, perfil=perfil))
            previo = json.dumps(datos)
            fuente = AdaptadorReproduccion(datos)
            casos = list(detectar(fuente))
            self.assertTrue(casos)
            orden = {hecho.id: hecho.orden for hecho in fuente.hechos}
            for caso in casos:
                vistos.add(caso.flujo)
                resultado = investigar(fuente, caso, "adaptativo")
                self.assertNotEqual(resultado["estado"], "respaldo", caso.id)
                self.assertEqual(resultado["efectos"], [])
                self.assertTrue(all(orden[h["id"]] <= caso.disparador.orden for h in resultado["hechos"]))
            self.assertEqual(json.dumps(datos), previo)
        self.assertEqual(vistos, set(FLUJOS))

    def test_api_investiga_el_caso_de_la_corrida_y_deja_el_replay_identico(self):
        base = self.iniciar_servidor()
        estado, replay = self.get(base, "/api/simulacion")
        self.assertEqual(estado, 200)
        params = {"revision": replay["revision_agentes"]}
        estado, catalogo = self.get(base, "/api/agentes/casos", **params)
        self.assertEqual(estado, 200)
        caso = catalogo["flujos"][0]["casos"][0]["id"]
        estado, resultado = self.get(base, "/api/agentes/investigacion", caso=caso, **params)
        self.assertEqual(estado, 200)
        self.assertEqual(resultado["caso"]["id"], caso)
        self.assertEqual(resultado["medicion"]["consultas"], 1)
        self.assertEqual(resultado["efectos"], [])
        estado, repetido = self.get(base, "/api/agentes/investigacion", caso=caso, **params)
        self.assertEqual(estado, 200)
        self.assertEqual(resultado["id"], repetido["id"])
        self.assertEqual(resultado["hechos"], repetido["hechos"])
        estado, fijo = self.get(base, "/api/agentes/investigacion", caso=caso, variante="fijo", **params)
        self.assertEqual((estado, fijo["modo"], fijo["medicion"]["consultas"]), (200, "fijo", 0))
        self.assertEqual(self.get(base, "/api/agentes/investigacion", caso="ausente", **params)[0], 404)
        self.assertEqual(self.get(base, "/api/agentes/casos", semilla=8, **params)[0], 409)
        self.assertEqual(self.get(base, "/api/agentes/casos")[0], 400)
        self.assertEqual(self.get(base, "/api/simulacion")[1], replay)

    def test_api_proyecta_seis_flujos_y_conserva_identidad_y_revision(self):
        base = self.iniciar_servidor()
        replay = self.get(base, "/api/simulacion")[1]
        revision = replay["revision_agentes"]
        catalogo = self.get(base, "/api/agentes/casos", revision=revision)[1]
        self.assertEqual(len(catalogo["flujos"]), 6)
        for flujo in catalogo["flujos"]:
            ficha = next(c for c in flujo["casos"] if c["proyectable"])
            consulta = partial(self.get, base, "/api/agentes/decision", revision=revision, caso=ficha["id"])
            estado, inicio = consulta()
            self.assertEqual(estado, 200)
            self.assertEqual(inicio["investigacion"]["caso"]["id"], ficha["id"])
            estado, fin = consulta(pasos=inicio["etapa"]["opciones"][-1]["id"])
            self.assertEqual(estado, 200)
            self.assertGreaterEqual(len(fin["alternativas"]), 2)
            self.assertEqual(fin["investigacion"]["id"], inicio["investigacion"]["id"])
            comparar = partial(self.get, base, "/api/agentes/comparacion", revision=revision, caso=ficha["id"],
                               pasos=inicio["etapa"]["opciones"][-1]["id"])
            estado, rama = comparar()
            self.assertEqual(estado, 200)
            self.assertEqual(rama["revision"], revision)
            self.assertEqual(rama["alternativa"]["estado_inicial"], replay["estado_inicial"])
            self.assertEqual(rama["caso"]["hecho_id"], ficha["hecho_id"])
        self.assertEqual(comparar(pasos="desconocido")[0], 400)
        self.assertEqual(comparar(revision="anterior")[0], 409)
        self.assertEqual(comparar(caso="otro")[0], 404)
        self.assertEqual(consulta(pasos="desconocido")[0], 400)
        self.assertEqual(consulta(contexto="desconocido")[0], 400)
        self.assertEqual(consulta(revision="antigua")[0], 409)
        self.assertEqual(consulta(caso="otra-entidad")[0], 404)
        self.assertEqual(self.get(base, "/api/simulacion")[1], replay)
        estado, evaluacion = self.get(base, "/api/agentes/evaluacion", timeout=30)
        self.assertEqual(estado, 200)
        self.assertEqual(len(evaluacion["corridas"]), 24)
        self.assertEqual(evaluacion["adaptativo"]["aciertos"], 16)
        estado, guia = self.get(base, "/api/agentes/guia", pasos="contactar,urgente,ordinaria")
        self.assertEqual((estado, guia["resultado"]["cumplida"]), (200, True))

    def test_api_modos_de_operacion(self):
        for modo in ("fijo", "desactivado"):
            with self.subTest(modo):
                base = self.iniciar_servidor(agentes=modo)
                estado, replay = self.get(base, "/api/simulacion")
                self.assertEqual(estado, 200)
                params = {"revision": replay["revision_agentes"]}
                estado, catalogo = self.get(base, "/api/agentes/casos", **params)
                if modo == "desactivado":
                    self.assertEqual(estado, 503)
                    for recurso in ("evaluacion", "decision", "guia", "comparacion"):
                        self.assertEqual(self.get(base, "/api/agentes/" + recurso)[0], 503)
                    continue
                self.assertEqual(catalogo["modo"], modo)
                caso = catalogo["flujos"][0]["casos"][0]["id"]
                estado, resultado = self.get(base, "/api/agentes/investigacion", caso=caso, variante="adaptativo", **params)
                self.assertEqual((estado, resultado["modo"], resultado["medicion"]["consultas"]), (200, modo, 0))

    def test_lago_fija_una_revision_y_respeta_la_hora_de_publicacion(self):
        temporal = self.enterContext(TemporaryDirectory())
        lago = Path(temporal)
        carpeta = lago / "semana"
        operacion = Operacion(Configuracion(inicio=date(2026, 11, 23), dias=7), "semana")
        list(enrutar(operacion.eventos(), Ritmo(operacion.inicio, 0), carpeta=carpeta,
                     minutos_lote=15, retraso=5))
        base = self.iniciar_servidor(lago=lago)
        consultar = partial(self.get, base, timeout=90)
        origen = {"via": "lago", "corrida": "semana"}
        estado, replay = consultar("/api/simulacion", **origen)
        self.assertEqual(estado, 200)
        params = {**origen, "revision": replay["revision_agentes"]}
        estado, catalogo = consultar("/api/agentes/casos", **params)
        self.assertEqual(estado, 200)
        caso = catalogo["flujos"][0]["casos"][0]
        estado, investigacion = consultar("/api/agentes/investigacion", caso=caso["id"], **params)
        self.assertEqual(estado, 200)
        self.assertEqual(investigacion["caso"]["corte"], caso["corte"])
        hecho = next(h for h in replay["eventos"] if h["id_evento"] == caso["hecho_id"])
        self.assertGreater(hecho["disponible_en"], hecho["conocido_en"])
        self.assertEqual(caso["corte"], hecho["disponible_en"])
        max(carpeta.glob("*.jsonl")).unlink()
        self.assertEqual(consultar("/api/agentes/casos", **params)[0], 409)

    def test_incidencia_investiga_solo_hechos_visibles_y_el_flujo_correcto(self):
        base = self.iniciar_servidor()
        estado, replay = self.get(base, "/api/simulacion")
        self.assertEqual(estado, 200)
        revision = replay["revision_agentes"]
        perdida = next(ep for ep in replay["seguimiento"] if ep["clase"] == "perdida")
        estado, respuesta = self.get(base, "/api/agentes/incidencia", incidencia=perdida["id"],
                                     revision=revision, corte=replay["inicio"])
        self.assertEqual(estado, 404)
        instante = perdida["hitos"][0]["hecho"]["disponible_en"]
        estado, respuesta = self.get(base, "/api/agentes/incidencia", incidencia=perdida["id"],
                                     revision=revision, corte=instante)
        self.assertEqual(estado, 200)
        investigacion = respuesta["investigacion"]
        self.assertEqual(investigacion["caso"]["flujo"], "bajo-costo")
        self.assertEqual(investigacion["autoridad"], "Gerencia")
        self.assertEqual(investigacion["revision"], revision)
        self.assertEqual(investigacion["efectos"], [])

        anteriores = [ep for ep in replay["seguimiento"] if ep["clase"] == "factura"
                      and ep["hitos"][0]["hecho"]["disponible_en"] < replay["inicio"]]
        factura = anteriores[0]
        estado, respuesta = self.get(base, "/api/agentes/incidencia", incidencia=factura["id"],
                                     revision=revision, corte=replay["inicio"])
        self.assertEqual(estado, 200)
        investigacion = respuesta["investigacion"]
        self.assertEqual(investigacion["caso"]["senal"], "vencimiento")
        self.assertTrue(all(hecho["disponible_en"] <= replay["inicio"] for hecho in investigacion["hechos"]))
        self.assertEqual(self.get(base, "/api/simulacion")[1], replay)
