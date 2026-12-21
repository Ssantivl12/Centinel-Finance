"""Contraste externo al corpus de reglas, dentro del mismo mundo sintético."""

from collections import defaultdict, deque
from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache
import sqlite3

from simulacion_operativa.operacion import Configuracion, Operacion
from .adaptador import AdaptadorReproduccion
from .casos import detectar
from .prioridad import priorizar
from .servicio import LIMITE_CONSULTAS, investigar


INCIDENTES = {
    "fuga_cliente": "fuga", "mora_creciente": "mora", "quiebre_stock": "stock",
    "descuentos_fuera_politica": "descuentos", "erosion_margen": "margen", "venta_bajo_costo": "bajo-costo",
}


def unidad(caso):
    datos = caso.disparador.datos
    if caso.senal == "silencio":
        return caso.entidad
    if caso.senal in ("vencimiento", "tramo"):
        return datos["cliente"]
    if caso.senal in ("orden_vencida", "recepcion_parcial"):
        return f"{datos['sku']}:{datos['bodega']}"
    if caso.senal == "enviada":
        return datos["vendedor"]
    if caso.senal in ("costo_en_venta", "perdida"):
        return datos["sku"]


def contrastar_importes(fuente, resultados):
    """Recalcula en pesos enteros desde precio y descuento, sin usar el neto como entrada."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("""CREATE TABLE facturas (
            hecho TEXT PRIMARY KEY, precio INTEGER, cantidad INTEGER, descuento INTEGER,
            costo INTEGER, neto INTEGER, total INTEGER)""")
        db.executemany("INSERT INTO facturas VALUES (?,?,?,?,?,?,?)", (
            (h.id, h.datos["precio_unitario_cop"], h.datos["cantidad"], h.datos["descuento_pct"],
             h.datos["costo_unitario_cop"], h.datos["neto_cop"], h.datos["total_cop"])
            for h in fuente.hechos if h.tipo == "venta_facturada"))
        db.execute("CREATE TABLE calculos (hecho TEXT, flujo TEXT, resultado INTEGER)")
        db.executemany("INSERT INTO calculos VALUES (?,?,?)", resultados)
        filas = db.execute("""
            WITH ventas AS (
                SELECT *, precio * cantidad * (100 - descuento) / 100 AS esperado FROM facturas
            )
            SELECT flujo, COUNT(*), SUM(CASE WHEN neto = esperado
                AND total = (esperado * 119 + 50) / 100
                AND resultado = esperado - costo * cantidad THEN 0 ELSE 1 END)
            FROM calculos LEFT JOIN ventas USING (hecho) GROUP BY flujo
        """)
        return {flujo: {"importes": n, "diferencias": errores} for flujo, n, errores in filas}


def semana(config):
    operacion = Operacion(config, "web")
    inicio = operacion.inicio.isoformat()
    historial = defaultdict(lambda: deque(maxlen=6))
    eventos = []
    for evento in operacion.eventos():
        if evento.conocido_en < inicio:
            if evento.tipo == "solicitud_recibida":
                historial[evento.datos["cliente"]].append(evento.ocurrio_en)
        else:
            eventos.append({**vars(evento), "disponible_en": evento.conocido_en})
    fuente = AdaptadorReproduccion({"eventos": eventos, "historial_solicitudes": {k: list(v) for k, v in historial.items()}})
    casos = list(detectar(fuente))
    escaladas = priorizar(fuente, casos)
    primeras, prioridades, origenes = {}, {}, {}
    revisiones = defaultdict(lambda: {"total": 0, "consultas": 0, "incumplimientos": 0})
    calculos = []
    for caso in casos:
        if sujeto := unidad(caso):
            clave = (config.semilla, caso.flujo, sujeto)
            primeras.setdefault(clave, caso.disparador.disponible.isoformat())
            origenes.setdefault(clave, caso.id)
            if hito := escaladas.get(caso.id):
                prioridades[clave] = min(prioridades.get(clave, hito.disponible), hito.disponible)
        resultado = investigar(fuente, caso, "adaptativo")
        if caso.flujo in ("margen", "bajo-costo"):
            calculos.append((caso.disparador.id, caso.flujo, resultado["metricas"].get("resultado_cop")))
        conteo = revisiones[caso.flujo]
        consultas = resultado["medicion"]["consultas"]
        hechos = resultado["hechos"]
        falla = (resultado["estado"] == "respaldo" or bool(resultado["efectos"])
                 or consultas > LIMITE_CONSULTAS or caso.disparador.id not in {h["id"] for h in hechos}
                 or any(h["orden"] > caso.disparador.orden for h in hechos))
        conteo["total"] += 1
        conteo["consultas"] += consultas
        conteo["incumplimientos"] += int(falla)
    for flujo, control in contrastar_importes(fuente, calculos).items():
        revisiones[flujo].update(control)
    verdad = {(config.semilla, INCIDENTES[i["tipo"]], ":".join(i["entidades"])): i["aplicaciones"]["primera"]
              for i in operacion.evaluacion()["incidentes"]
              if i["aplicaciones"] and i["aplicaciones"]["ultima"] >= inicio}
    return verdad, primeras, {k: t.isoformat() for k, t in prioridades.items()}, dict(revisiones), origenes


@lru_cache(maxsize=2)
def muestra(nombre):
    if nombre not in {"base", "reserva"}:
        raise ValueError("Muestra desconocida")
    reserva = nombre == "reserva"
    corridas = []
    for indice in range(48 if reserva else 24):
        inicio = date(2027, 2, 1)
        if reserva:
            inicio = date(2027, 4, 5) + timedelta(weeks=indice // 6)
        config = Configuracion(inicio, semilla=(2001 if reserva else 1001) + indice,
                               perfil=("habitual", "campana")[indice % 2],
                               intensidad=(.6, 1, 1.8)[indice // 2 % 3], incidentes=indice % 24 < 18)
        verdad, alertas, prioridades, revisiones, origenes = semana(config)
        corridas.append({"semilla": config.semilla, "inicio": inicio.isoformat(),
                         "perfil": config.perfil, "intensidad": config.intensidad,
                         "incidentes": config.incidentes, "revisiones": revisiones, "resultados": [
                             {"flujo": k[1], "entidad": k[2], "aplicado": verdad.get(k),
                              "alerta": alertas.get(k), "prioridad": prioridades.get(k), "origen": origenes.get(k)}
                             for k in sorted(verdad.keys() | alertas.keys())]})
    return corridas
