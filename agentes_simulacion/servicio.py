"""Arnés de investigación y resultados verificables para la API del simulador."""

import json
from datetime import timedelta
from hashlib import sha256
from statistics import median
from time import perf_counter_ns
from typing import Literal

from .casos import AUTORIDADES, FLUJOS, TITULOS, detectar
from .contratos import Caso, Consulta, Evidencia
from .politica import CONSULTAS, VERSION_POLITICA, concluir, siguiente_consulta
from .prioridad import CRITERIOS, priorizar


VERSION_CONTRATO = 1
LIMITE_CONSULTAS = 2
Modo = Literal["adaptativo", "fijo"]


class EvidenciaInvalida(Exception):
    """La consulta devolvió hechos fuera de su contrato."""


def serializar_caso(caso):
    return {
        "id": caso.id, "flujo": caso.flujo, "senal": caso.senal,
        "titulo": TITULOS[caso.senal], "entidad": caso.entidad,
        "autoridad": AUTORIDADES.get(caso.senal, FLUJOS[caso.flujo]["autoridad"]),
        "corte": caso.disparador.disponible.isoformat(), "hecho_id": caso.disparador.id,
    }


def catalogo(fuente: Evidencia, modo: Modo):
    casos = list(detectar(fuente))
    prioridades = priorizar(fuente, casos)
    por_flujo = {flujo: [] for flujo in FLUJOS}
    for caso in casos:
        ficha = serializar_caso(caso)
        if hito := prioridades.get(caso.id):
            ficha["prioridad"] = {"fecha": hito.disponible.isoformat(), "hecho_id": hito.id}
        por_flujo[caso.flujo].append(ficha)
    return {
        "version_contrato": VERSION_CONTRATO,
        "modo": modo,
        "flujos": [{"id": flujo, **info, "casos": por_flujo[flujo], "criterio": CRITERIOS[flujo]}
                   for flujo, info in FLUJOS.items()],
    }


def verificar_consulta(fuente, consulta, caso, hechos):
    entidad = caso.entidad
    autorizados = {}
    pedidos = set()
    for hecho in fuente.hechos[:caso.disparador.orden + 1]:
        autorizados[hecho.id] = hecho
        if (caso.flujo == "fuga" and hecho.tipo == "solicitud_recibida"
                and hecho.datos.get("cliente") == entidad):
            pedidos.add(hecho.entidad)
    ultimo_pedido = caso.historial[-1] if caso.historial else None
    financiero_cliente = {"bloqueo_despacho_aplicado", "bloqueo_despacho_levantado"}
    financiero_factura = {"factura_vencida", "tramo_mora_alcanzado", "pago_verificado"}
    pedidos_comerciales = {"solicitud_recibida", "cotizacion_enviada", "revision_resuelta", "cotizacion_aceptada",
                           "cotizacion_vencida", "pedido_confirmado", "confirmacion_pendiente", "ventana_vencida"}
    ordenes_bodega = {"oc_emitida", "oc_vencida", "recepcion_registrada"}

    def en_alcance(hecho):
        tipo, datos = hecho.tipo, hecho.datos
        if consulta == Consulta.PEDIDO:
            return ((tipo in pedidos_comerciales and hecho.entidad == entidad)
                    or (tipo == "venta_facturada" and datos.get("pedido_id") == entidad))
        if consulta == Consulta.COSTO_Y_LISTA:
            return tipo in {"costo_actualizado", "lista_actualizada"} and hecho.entidad == caso.disparador.datos["sku"]
        if caso.flujo == "fuga":
            if consulta == Consulta.FINANZAS and tipo == "bloqueo_despacho_aplicado":
                return hecho.entidad == entidad
            motivo = "stock" if consulta == Consulta.ABASTECIMIENTO else "condicion_financiera"
            return (hecho.entidad in pedidos and tipo == "confirmacion_pendiente"
                    and datos.get("motivo") == motivo and hecho.disponible >= ultimo_pedido)
        if consulta == Consulta.ABASTECIMIENTO:
            return hecho.entidad == entidad and tipo in ordenes_bodega
        return ((tipo in financiero_cliente and hecho.entidad == entidad)
                or (tipo in financiero_factura and entidad in {hecho.entidad, datos.get("cliente")}))

    if len(hechos) > 8 or len({hecho.id for hecho in hechos}) != len(hechos):
        raise EvidenciaInvalida("Volumen o identidad de evidencia inválidos")
    if any(autorizados.get(hecho.id) != hecho or hecho.disponible > caso.disparador.disponible
           or not en_alcance(hecho) for hecho in hechos):
        raise EvidenciaInvalida("Evidencia fuera de la entidad, consulta o corte")
    return hechos


def investigar(fuente: Evidencia, caso: Caso, modo: Modo):
    revision = fuente.revision
    inicio = perf_counter_ns()
    disparador = caso.disparador
    ficha = serializar_caso(caso)
    info = FLUJOS[caso.flujo]
    evidencia_inicial = {hecho.id: hecho for hecho in (disparador, *caso.soporte)}
    traza = [{"etapa": "senal", "titulo": TITULOS[caso.senal], "hechos": [disparador.id]}]
    observaciones = {}
    degradado = False
    for _ in range(LIMITE_CONSULTAS if modo == "adaptativo" else 0):
        consulta = siguiente_consulta(caso, observaciones)
        if consulta is None:
            break
        antes = perf_counter_ns()
        try:
            hechos = verificar_consulta(fuente, consulta, caso, fuente.consultar(consulta, caso))
        except (EvidenciaInvalida, OSError, ValueError, KeyError):
            degradado = True
            observaciones.clear()
            traza.append({"etapa": "consulta", "titulo": CONSULTAS[consulta], "resultado": "no_verificable",
                          "hechos": [], "ms": (perf_counter_ns() - antes) / 1_000_000})
            break
        observaciones[consulta] = hechos
        estado_consulta = ("encontrada" if any(hecho.id not in evidencia_inicial for hecho in hechos) else
                           "sin_novedades" if hechos else "sin_registros")
        traza.append({"etapa": "consulta", "titulo": CONSULTAS[consulta], "resultado": estado_consulta,
                      "hechos": [hecho.id for hecho in hechos], "ms": (perf_counter_ns() - antes) / 1_000_000})

    resultado, resumen, siguiente = concluir(caso, observaciones)
    evidencia = evidencia_inicial.copy()
    for hechos in observaciones.values():
        evidencia.update((hecho.id, hecho) for hecho in hechos)
    if degradado:
        for paso in traza:
            if paso.get("resultado") in {"encontrada", "sin_novedades"}:
                paso["resultado"] = "descartada"
                paso["hechos"] = []
    estado = ("respaldo" if degradado else
              "causa_abierta" if caso.flujo == "fuga" else
              "requiere_revision" if caso.flujo == "bajo-costo" else "requiere_decision")
    traza.append({"etapa": "verificacion", "titulo": "Comprobar la evidencia al corte", "hechos": list(evidencia)})
    traza.append({"etapa": "persona", "titulo": ficha["autoridad"], "hechos": []})
    metricas = {}
    if caso.historial:
        fechas = caso.historial
        metricas["dias_sin_pedido"] = (disparador.disponible - fechas[-1]) / timedelta(days=1)
        metricas["intervalo_habitual_dias"] = median(b - a for a, b in zip(fechas, fechas[1:])) / timedelta(days=1)
    if caso.flujo in {"bajo-costo", "margen"}:
        datos = disparador.datos
        metricas["resultado_cop"] = datos["neto_cop"] - datos["costo_unitario_cop"] * datos["cantidad"]

    identidad = sha256(f"{revision}:{caso.id}:{VERSION_CONTRATO}:{VERSION_POLITICA}:{modo}".encode()).hexdigest()
    informe = {
        "id": identidad, "version_contrato": VERSION_CONTRATO, "version_politica": VERSION_POLITICA,
        "revision": revision, "modo": modo,
        "caso": ficha, "estado": estado, "resultado": resultado,
        "resumen": resumen, "siguiente_paso": siguiente, "autoridad": ficha["autoridad"], "tipo": info["tipo"],
        "hechos": [{"id": hecho.id, "tipo": hecho.tipo, "entidad": hecho.entidad, "fuente": hecho.fuente,
                    "ocurrio_en": hecho.ocurrio.isoformat(), "conocido_en": hecho.conocido.isoformat(),
                    "disponible_en": hecho.disponible.isoformat(), "orden": hecho.orden}
                   for hecho in sorted(evidencia.values(), key=lambda referenciado: referenciado.orden)],
        "historial_solicitudes": [fecha.isoformat() for fecha in caso.historial],
        "metricas": metricas, "traza": traza, "efectos": [],
        "medicion": {"consultas": sum(paso["etapa"] == "consulta" for paso in traza),
                     "llamadas_modelo": 0, "ms": (perf_counter_ns() - inicio) / 1_000_000},
    }
    contenido = {k: v for k, v in informe.items() if k not in ("medicion", "traza")}
    contenido["traza"] = [{k: v for k, v in p.items() if k != "ms"} for p in traza]
    informe["huella_informe"] = sha256(json.dumps(contenido, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return informe


def buscar(fuente: Evidencia, caso_id: str):
    return next((caso for caso in detectar(fuente) if caso.id == caso_id), None)


def buscar_por_hechos(fuente: Evidencia, identidades, flujos):
    candidatos = (caso for caso in detectar(fuente)
                  if caso.disparador.id in identidades and caso.flujo in flujos)
    return max(candidatos, key=lambda caso: caso.disparador.orden, default=None)
