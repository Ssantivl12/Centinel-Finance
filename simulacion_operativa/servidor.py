"""API de reproducción y servidor opcional del frontend del simulador."""

import argparse
from collections import defaultdict, deque
from datetime import date, datetime, time
from functools import lru_cache, partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from agentes_simulacion.adaptador import AdaptadorReproduccion, revision_replay
from agentes_simulacion.medicion import informe
from agentes_simulacion.servicio import buscar, buscar_por_hechos, catalogo, investigar

from .intervencion import Intervencion
from .decisiones import SENALES, proyectar
from .enrutador import Ritmo, carpeta_corrida, enrutar, leer_lago
from .operacion import COLOMBIA, DIA, Configuracion, Operacion
from .seguimiento import Seguimiento, hechos_visibles

FLUJOS_POR_INCIDENCIA = {
    "factura": {"mora"}, "bloqueo": {"mora"}, "reposicion": {"stock"},
    "pedido": {"mora", "stock"}, "oferta": {"descuentos"}, "perdida": {"bajo-costo"},
}


def preparar_reproduccion(eventos, inicio, dias):
    fin = inicio + dias * DIA
    stock = {}
    transito = {}
    recepciones = {}
    zonas = {}
    historial_solicitudes = defaultdict(lambda: deque(maxlen=6))
    observados = []
    seguimiento = Seguimiento(inicio)
    for evento in eventos:
        momento = datetime.fromisoformat(evento["disponible_en"])
        if momento >= fin:
            break
        datos = evento["datos"]
        identidad = evento["entidad_id"]
        pedido = datos.get("pedido_id", identidad)
        zona = datos.get("bodega") or zonas.get(pedido)
        if zona:
            zonas[identidad] = zona
        evidencia = {**evento, "zona": zona}
        seguimiento.observar(evidencia, momento)
        if momento >= inicio:
            observados.append(evidencia)
            continue
        if evento["tipo"] == "solicitud_recibida" and datos.get("cliente"):
            historial_solicitudes[datos["cliente"]].append(evento["ocurrio_en"])
        if "disponible" in datos and "sku" in datos and "bodega" in datos:
            stock[f"{datos['sku']}:{datos['bodega']}"] = datos["disponible"]
        if evento["tipo"] == "pedido_despachado":
            transito[identidad] = zona
        elif evento["tipo"] == "pedido_entregado":
            transito.pop(identidad, None)
        elif evento["tipo"] == "oc_emitida":
            recepciones[identidad] = zona
        elif evento["tipo"] == "recepcion_registrada" and datos["pendientes"] == 0:
            recepciones.pop(identidad, None)
    return {
        "inicio": inicio.isoformat(),
        "fin": fin.isoformat(),
        "estado_inicial": {"stock": stock, "transito": transito, "recepciones": recepciones},
        "historial_solicitudes": {cliente: list(fechas) for cliente, fechas in historial_solicitudes.items()},
        "eventos": observados,
        "seguimiento": seguimiento.episodios(),
    }


@lru_cache(maxsize=8)
def reproducir_directa(config):
    operacion = Operacion(config, "web")
    hechos = enrutar(operacion.eventos(), Ritmo(operacion.inicio, 0))
    return preparar_reproduccion(hechos, operacion.inicio, config.dias)


class ServidorSimulacion(SimpleHTTPRequestHandler):
    def __init__(self, *args, web=None, lago=None, agentes="adaptativo", **kwargs):
        self.web = web
        self.lago = lago
        self.agentes = agentes
        super().__init__(*args, directory=web, **kwargs)

    def enviar_json(self, valor, estado=200):
        datos = json.dumps(valor, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(estado)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(datos)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(datos)

    def log_request(self, code="-", size="-"):
        ruta = urlsplit(self.path).path
        if ruta.startswith("/api/agentes/"):
            self.log_message("%s %s %s %s", self.command, ruta, code, size)
        else:
            super().log_request(code, size)

    def simulacion(self, consulta):
        params = {clave: valores[-1] for clave, valores in parse_qs(consulta).items()}
        inicio = date.fromisoformat(params.get("inicio", "2026-11-23"))
        dias = int(params.get("dias", "7"))
        if not 1 <= dias <= 31:
            raise ValueError("Selecciona entre 1 y 31 días para la reproducción web")
        via = params.get("via", "directa")
        if via == "lago" and self.lago:
            corrida = carpeta_corrida(self.lago, params.get("corrida", ""))
            corte = datetime.combine(inicio, time.min, COLOMBIA)
            return preparar_reproduccion(leer_lago(corrida, corte + dias * DIA), corte, dias)
        if via != "directa":
            raise ValueError("El lector de lotes requiere un lago configurado")
        return reproducir_directa(self.configuracion(params))

    @staticmethod
    def configuracion(params):
        return Configuracion(
            inicio=date.fromisoformat(params.get("inicio", "2026-11-23")),
            dias=int(params.get("dias", "7")),
            semilla=int(params.get("semilla", "7")),
            perfil=params.get("perfil", "habitual"),
            intensidad=float(params.get("intensidad", "1")),
            duracion=float(params.get("duracion", "1")),
            incidentes=params.get("incidentes", "1") == "1",
        )

    def consulta_agente(self, url):
        if self.agentes == "desactivado":
            return self.enviar_json({"error": "Las investigaciones están desactivadas en este entorno."}, 503)
        params = parse_qs(url.query)
        if url.path == "/api/agentes/evaluacion":
            return self.enviar_json(informe(params.get("muestra", ["base"])[-1]))
        if url.path == "/api/agentes/guia":
            return self.proyeccion(params)
        revision = params.get("revision", [""])[-1]
        if not revision:
            return self.enviar_json({"error": "Selecciona primero una corrida."}, 400)
        datos = self.simulacion(url.query)
        fuente = AdaptadorReproduccion(datos)
        if fuente.revision != revision:
            return self.enviar_json({"error": "La fuente cambió desde que cargaste la corrida."}, 409)
        if url.path == "/api/agentes/casos":
            fichas = catalogo(fuente, self.agentes)
            for flujo in fichas["flujos"]:
                for ficha in flujo["casos"]:
                    ficha["proyectable"] = ficha["senal"] in SENALES
            return self.enviar_json(fichas)
        if url.path == "/api/agentes/incidencia":
            return self.investigar_incidencia(datos, params, fuente.revision)
        caso = buscar(fuente, params.get("caso", [""])[-1])
        if caso is None:
            return self.enviar_json({"error": "Ese caso no pertenece a la corrida seleccionada."}, 404)
        if url.path == "/api/agentes/comparacion":
            valores = {k: v[-1] for k, v in params.items()}
            if valores.get("via", "directa") != "directa":
                return self.enviar_json({"error": "Los lotes publicados solo permiten lectura. Elige generación directa."}, 400)
            contexto = valores.get("contexto", "base")
            investigacion = investigar(fuente, caso, self.agentes)
            try:
                ruta = proyectar(caso, investigacion, contexto, [valores.get("pasos", "")])
            except ValueError:
                return self.enviar_json({"error": "Elige una acción disponible para este hecho."}, 400)
            decision = ruta["historial"][0]
            config = self.configuracion(valores)
            rama = Intervencion(config, caso, decision, contexto == "tension")
            hechos = enrutar(rama.eventos(), Ritmo(rama.inicio, 0))
            alternativa = preparar_reproduccion(hechos, rama.inicio, config.dias)
            if not rama.activa:
                raise ValueError("No se encontró el hecho de origen")
            return self.enviar_json({"revision": revision, "caso": investigacion["caso"],
                                     "investigacion": investigacion,
                                     "decision": decision, "alternativa": alternativa})
        if url.path == "/api/agentes/decision":
            return self.proyeccion(params, caso, investigar(fuente, caso, self.agentes))
        modo = "fijo" if params.get("variante") == ["fijo"] else self.agentes
        resultado = investigar(fuente, caso, modo)
        self.log_message("agente id=%s flujo=%s modo=%s estado=%s consultas=%s ms=%.1f",
                         resultado["id"][:12], caso.flujo, modo, resultado["estado"],
                         resultado["medicion"]["consultas"], resultado["medicion"]["ms"])
        return self.enviar_json(resultado)

    def proyeccion(self, params, caso=None, investigacion=None):
        try:
            resultado = proyectar(caso, investigacion, params.get("contexto", ["base"])[-1],
                                  params.get("pasos", [""])[-1].split(",") if "pasos" in params else [])
        except ValueError:
            return self.enviar_json({"error": "Esta ruta no está disponible para el caso elegido."}, 400)
        self.enviar_json(resultado)

    def investigar_incidencia(self, datos, params, revision):
        inicio = datetime.fromisoformat(datos["inicio"])
        fin = datetime.fromisoformat(datos["fin"])
        corte = datetime.fromisoformat(params.get("corte", [""])[-1])
        if corte.utcoffset() is None or not inicio <= corte < fin:
            return self.enviar_json({"error": "Selecciona un momento dentro de la corrida."}, 400)
        identidad = params.get("incidencia", [""])[-1]
        episodio = next((item for item in datos["seguimiento"] if item["id"] == identidad), None)
        visibles = hechos_visibles(episodio, corte) if episodio else []
        if not visibles:
            return self.enviar_json({"error": "La incidencia todavía no está disponible en este momento."}, 404)
        flujos = FLUJOS_POR_INCIDENCIA.get(episodio["clase"])
        if not flujos:
            return self.enviar_json({"investigacion": None})
        anteriores = {h["id_evento"]: h for h in visibles if datetime.fromisoformat(h["disponible_en"]) < inicio}
        al_corte = [h for h in datos["eventos"] if datetime.fromisoformat(h["disponible_en"]) <= corte]
        fuente = AdaptadorReproduccion({**datos, "eventos": [*anteriores.values(), *al_corte]}, revision=revision)
        caso = buscar_por_hechos(fuente, {h["id_evento"] for h in visibles}, flujos)
        resultado = investigar(fuente, caso, self.agentes) if caso else None
        if resultado:
            self.log_message("agente incidencia id=%s estado=%s consultas=%s", resultado["id"][:12],
                             resultado["estado"], resultado["medicion"]["consultas"])
        return self.enviar_json({"investigacion": resultado})

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/api/simulacion":
            try:
                datos = self.simulacion(url.query)
                self.enviar_json({**datos, "revision_agentes": revision_replay(datos)})
            except (ValueError, OSError, KeyError, OverflowError) as error:
                self.enviar_json({"error": str(error)}, 400)
        elif url.path in ("/api/agentes/casos", "/api/agentes/investigacion", "/api/agentes/incidencia",
                          "/api/agentes/decision", "/api/agentes/evaluacion", "/api/agentes/guia", "/api/agentes/comparacion"):
            try:
                self.consulta_agente(url)
            except (ValueError, OSError, KeyError, OverflowError):
                self.enviar_json({"error": "No se pudo leer esta corrida. Comprueba su configuración y vuelve a cargarla."}, 400)
        elif url.path == "/api/lago":
            disponibles = (
                sorted(carpeta.name for carpeta in self.lago.iterdir()
                       if carpeta.is_dir() and next(carpeta.glob("*.jsonl"), None))
                if self.lago and self.lago.is_dir() else []
            )
            self.enviar_json({"configurado": self.lago is not None, "corridas": disponibles})
        elif self.web is not None and not url.path.startswith("/api/"):
            super().do_GET()
        else:
            self.send_error(404)

    def do_HEAD(self):
        if self.web is None or urlsplit(self.path).path.startswith("/api/"):
            self.send_error(404)
        else:
            super().do_HEAD()

    def list_directory(self, path):
        self.send_error(404)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--host", default="127.0.0.1")
    cli.add_argument("--puerto", type=int, default=8010)
    cli.add_argument("--web", type=Path, help="Directorio dist del frontend compilado")
    cli.add_argument("--lago", type=Path, help="Volumen con lotes públicos del simulador")
    cli.add_argument("--agentes", choices=("adaptativo", "fijo", "desactivado"), default="adaptativo",
                     help="Modo de investigación disponible en este entorno")
    args = cli.parse_args()
    if args.web and not (args.web / "index.html").is_file():
        cli.error("--web debe apuntar a un frontend compilado con index.html")
    manejador = partial(ServidorSimulacion, web=args.web, lago=args.lago, agentes=args.agentes)
    with ThreadingHTTPServer((args.host, args.puerto), manejador) as servidor:
        print(f"Simulador disponible en http://{args.host}:{servidor.server_port}", flush=True)
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
