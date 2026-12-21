"""Métricas deterministas de detección e investigación en los seis flujos."""

from datetime import datetime
from math import ceil
from statistics import median

from .casos import FLUJOS, detectar
from .evaluacion import DATASET, escenarios, fuente_del_ejemplo
from .validacion import muestra
from .prioridad import CRITERIOS
from .servicio import LIMITE_CONSULTAS, investigar


_POSITIVOS_ADICIONALES = {
    "cotizacion-vencida": (("descuentos", "enviada", "PED1"),),
    "cotizacion-facturada-con-perdida-y-cambio-de-costo": (("descuentos", "enviada", "PED1"),),
    "pago-verificado-antes-del-levantamiento": (("mora", "tramo", "FAC1"),),
    "recepcion-parcial-y-recepcion-del-saldo": (("stock", "orden_vencida", "OC1"),),
    "pausa-con-bloqueo-financiero-y-stock-de-otro-cliente": (
        ("mora", "bloqueo", "C-01"), ("stock", "pendiente_stock", "PED2")),
    "pausa-con-un-pedido-en-espera-por-stock": (("stock", "pendiente_stock", "PED1"),),
    "pausa-con-dos-indicios": (
        ("mora", "pendiente_financiero", "PED1"), ("stock", "pendiente_stock", "PED2")),
    "pausa-con-pendiente-resuelto": (("stock", "pendiente_stock", "PED1"),),
}


def _negativos():
    """Secuencias sintéticas donde falta una condición necesaria del disparador."""
    return [
        {"id": "negativo-descuentos-autorizada-version-distinta", "historial": {}, "eventos": [
            ["cotizacion_enviada", "PED-N", "canal_externo", {"version": 1, "autorizacion": "A1"}],
            ["cotizacion_aceptada", "PED-N", "cliente", {"version": 2}],
        ], "flujo": "descuentos"},
        {"id": "negativo-fuga-pocas-solicitudes", "historial": {"C-N": [4, 3]}, "eventos": [
            ["solicitud_recibida", "PED-N", "cliente", {"cliente": "C-N"}],
            ["corte_operativo", "corte", "calendario", {}],
        ], "flujo": "fuga"},
        {"id": "negativo-mora-pago-sin-vencimiento", "historial": {}, "eventos": [
            ["pago_verificado", "FAC-N", "cartera", {"cliente": "C-N", "saldo_cop": 0}],
        ], "flujo": "mora"},
        {"id": "negativo-stock-recepcion-sin-orden-atrasada", "historial": {}, "eventos": [
            ["recepcion_registrada", "OC-N", "bodega", {"cantidad": 10, "pendientes": 0}],
        ], "flujo": "stock"},
        {"id": "negativo-margen-costo-no-coincide", "historial": {}, "eventos": [
            ["costo_actualizado", "SKU-N", "proveedor", {"costo_unitario_cop": 100}],
            ["venta_facturada", "FAC-N", "facturacion", {"pedido_id": "PED-N", "sku": "SKU-N",
             "costo_unitario_cop": 101, "cantidad": 1, "neto_cop": 120}],
        ], "flujo": "margen"},
        {"id": "negativo-bajo-costo-en-equilibrio", "historial": {}, "eventos": [
            ["venta_facturada", "FAC-N", "facturacion", {"pedido_id": "PED-N", "sku": "SKU-N",
             "costo_unitario_cop": 100, "cantidad": 2, "neto_cop": 200}],
        ], "flujo": "bajo-costo"},
    ]


def _clave(caso):
    return (caso.flujo, caso.senal, caso.entidad)


def _ratio(numerador, denominador):
    return numerador / denominador if denominador else None


def _metricas_deteccion(verdaderos, detectados):
    vp = len(verdaderos & detectados)
    fp = len(detectados - verdaderos)
    fn = len(verdaderos - detectados)
    return {"vp": vp, "fp": fp, "fn": fn,
            "precision": _ratio(vp, vp + fp), "sensibilidad": _ratio(vp, vp + fn)}


def _resumen(filas):
    tiempos = sorted(fila["ms"] for fila in filas if "ms" in fila)
    return {
        "total": len(filas),
        "p95_ms": round(tiempos[ceil(.95 * len(tiempos)) - 1], 3) if tiempos else None,
        **{campo: sum(fila.get(campo, 0) for fila in filas)
           for campo in ("aciertos", "consultas", "llamadas_modelo", "efectos", "fuera_de_alcance")},
    }


def _calificar(resultado, etiqueta):
    flujo, _, _, esperado, requeridos, excluidos = etiqueta
    estado = ("requiere_revision" if flujo == "bajo-costo" else
              "causa_abierta" if flujo == "fuga" else "requiere_decision")
    ids = {hecho["id"] for hecho in resultado["hechos"]}
    medicion = resultado["medicion"]
    infraccion = (bool(ids.intersection(map(str, excluidos))) or resultado["estado"] != estado
                  or bool(resultado["efectos"]) or medicion["consultas"] > LIMITE_CONSULTAS)
    acierto = not infraccion and resultado["resultado"] == esperado and set(map(str, requeridos)) <= ids
    return {**medicion, "aciertos": acierto, "efectos": len(resultado["efectos"]), "fuera_de_alcance": infraccion}


def _comparar(corridas, flujo):
    registros = [fila for c in corridas for fila in c["resultados"] if not flujo or fila["flujo"] == flujo]
    revisiones = [r for c in corridas for f, r in c["revisiones"].items() if not flujo or f == flujo]
    aplicados = {(i, "incidente") for i, r in enumerate(registros) if r["aplicado"]}

    def calcular(campo):
        alertas = set()
        for i, fila in enumerate(registros):
            if fecha := fila[campo]:
                previa = fila["aplicado"] and datetime.fromisoformat(fecha) < datetime.fromisoformat(fila["aplicado"])
                alertas.add((i, "previa" if previa else "incidente"))
        return _metricas_deteccion(aplicados, alertas)

    demoras = [(datetime.fromisoformat(r["prioridad"]) - datetime.fromisoformat(r["alerta"])).total_seconds() / 3600
               for r in registros if r["prioridad"] and r["prioridad"] != r["alerta"]]
    return {"incidentes": calcular("alerta"), "prioridades": calcular("prioridad"),
            "diferidas": len(demoras), "mediana_horas": round(median(demoras), 1) if demoras else None,
            "revisiones": {k: sum(r.get(k, 0) for r in revisiones)
                           for k in ("total", "consultas", "incumplimientos", "importes", "diferencias")}}


def informe(nombre="base"):
    """Una ejecución por variante y etiqueta. El total y el desglose comparten mediciones."""
    ejemplos, negativos = escenarios(), _negativos()
    ampliacion = escenarios(DATASET.with_name("casos_revision_v2.json"))
    esperados, detectados = set(), set()
    filas = {"fijo": [], "adaptativo": []}
    originales = {ejemplo["id"] for ejemplo in ejemplos + negativos}
    for ejemplo in ejemplos + negativos + ampliacion:
        identidad = ejemplo["id"]
        fuente = fuente_del_ejemplo(ejemplo)
        casos = {_clave(caso): caso for caso in detectar(fuente)}
        if identidad in originales:
            detectados.update((identidad, *clave) for clave in casos)
            esperados.update((identidad, *clave) for clave in _POSITIVOS_ADICIONALES.get(identidad, ()))
        for etiqueta in ejemplo.get("esperado", ()):
            flujo, senal, entidad = etiqueta[:3]
            if identidad in originales:
                esperados.add((identidad, flujo, senal, entidad))
            caso = casos.get((flujo, senal, entidad))
            for modo in filas:
                medida = _calificar(investigar(fuente, caso, modo), etiqueta) if caso else {}
                filas[modo].append({"flujo": flujo, "original": identidad in originales, **medida})

    corridas = muestra(nombre)

    def resumen(flujo=None):
        def filtrar(claves):
            return {c for c in claves if flujo is None or c[1] == flujo}

        return {
            **_comparar(corridas, flujo),
            "deteccion": _metricas_deteccion(filtrar(esperados), filtrar(detectados)),
            "diagnosticos": {modo: _resumen([f for f in datos if flujo is None or f["flujo"] == flujo])
                             for modo, datos in filas.items()},
            **{modo: _resumen([f for f in datos if f["original"] and (flujo is None or f["flujo"] == flujo)])
               for modo, datos in filas.items()},
        }

    limites = [
        "Cada señal se cuenta una vez por secuencia, flujo, tipo y entidad. Se incluyen seis secuencias de control sin alertas.",
        "La rúbrica original conserva 16 diagnósticos. La ampliación añade 26 comprobaciones de resultado y fuentes sobre siete secuencias distintas.",
        "El tiempo se mide dentro del investigador local, sin incluir la red. Estas secuencias no permiten estimar anticipación frente a una pérdida real.",
        "Los aciertos no miden la calidad de una decisión ni el impacto comercial. Los objetivos de las proyecciones son supuestos didácticos.",
    ]
    if esperados != detectados:
        limites.append(f"Discrepancias de etiquetado o detección en {len(esperados ^ detectados)} señales.")
    return {"muestra": nombre, "criterios": CRITERIOS, "corridas": corridas, "secuencias": len(ejemplos) + len(negativos), "negativas": len(negativos),
            **resumen(), "flujos": [{"flujo": flujo, **resumen(flujo)} for flujo in FLUJOS], "limites": limites}
