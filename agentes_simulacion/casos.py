"""Señales que abren una investigación, sin cambiar el estado de la operación."""

from collections import defaultdict
from datetime import timedelta
from statistics import median

from .contratos import Caso, Evidencia


FLUJOS = {
    "descuentos": {"titulo": "Cotizaciones", "alcance": "Distingue si la oferta se envió, se aceptó, venció o llegó a factura.",
                   "autoridad": "Supervisión Comercial", "tipo": "Decisión humana"},
    "fuga": {"titulo": "Clientes que dejaron de pedir", "alcance": "Contrasta la pausa en los pedidos con señales de Cartera y Bodega.",
             "autoridad": "Comercial", "tipo": "Decisión humana"},
    "mora": {"titulo": "Cartera", "alcance": "Separa el vencimiento, la restricción, el pago y el levantamiento.",
             "autoridad": "Cartera y Dirección Financiera", "tipo": "Decisión humana"},
    "stock": {"titulo": "Faltantes de stock", "alcance": "Distingue el atraso de una orden, la recepción y el pedido pendiente.",
              "autoridad": "Compras, Bodega y Logística", "tipo": "Decisión humana"},
    "margen": {"titulo": "Presión sobre el margen", "alcance": "Vincula un costo observado con una venta y la revisión visible de lista.",
               "autoridad": "Comercial y Gerencia", "tipo": "Decisión humana"},
    "bajo-costo": {"titulo": "Ventas bajo costo", "alcance": "Comprueba la pérdida de una factura y prepara el informe.",
                   "autoridad": "Gerencia", "tipo": "Acuse de revisión"},
}

TITULOS = {
    "enviada": "Cotización enviada sin revisión",
    "aceptada": "El cliente aceptó la cotización",
    "vencida": "La cotización venció",
    "facturada": "La cotización llegó a facturación",
    "silencio": "Un cliente supera su pausa habitual",
    "vencimiento": "Una factura llega al vencimiento",
    "tramo": "Una factura cambia de tramo de mora",
    "pendiente_financiero": "Un pedido espera por condición financiera",
    "bloqueo": "Cartera aplica un bloqueo de despacho",
    "pago": "Cartera verifica el pago de una factura vencida",
    "levantamiento": "Dirección Financiera levanta un bloqueo",
    "orden_vencida": "Se atrasó una orden de reposición",
    "recepcion_parcial": "Bodega registra una recepción parcial",
    "recepcion_completa": "Bodega recibe el saldo de una orden atrasada",
    "pendiente_stock": "Un pedido espera por stock",
    "costo_en_venta": "Una venta usa un costo actualizado",
    "perdida": "Se factura una venta bajo costo",
}

AUTORIDADES = {
    "vencimiento": "Cartera",
    "tramo": "Cartera",
    "pendiente_financiero": "Cartera",
    "bloqueo": "Dirección Financiera",
    "pago": "Cartera",
    "levantamiento": "Logística",
    "orden_vencida": "Compras",
    "recepcion_parcial": "Bodega y Compras",
    "recepcion_completa": "Bodega",
    "pendiente_stock": "Bodega y Comercial",
}


def detectar(fuente: Evidencia):
    historial = defaultdict(list, {cliente: list(fechas) for cliente, fechas in fuente.historial.items()})
    silenciados = set()
    ofertas, costos, vencidas = {}, {}, set()
    ordenes_vencidas = set()
    for hecho in fuente.hechos:
        tipo, entidad, datos = hecho.tipo, hecho.entidad, hecho.datos
        if tipo == "solicitud_recibida":
            cliente = datos["cliente"]
            historial[cliente] = sorted(set([*historial[cliente], hecho.ocurrio]))[-6:]
        elif tipo == "corte_operativo":
            for cliente, fechas in sorted(historial.items()):
                if cliente in silenciados or len(fechas) < 4:
                    continue
                intervalo = median(b - a for a, b in zip(fechas, fechas[1:]))
                if hecho.disponible - fechas[-1] >= max(timedelta(days=2), 2 * intervalo):
                    silenciados.add(cliente)
                    yield Caso("fuga", "silencio", cliente, hecho, historial=tuple(fechas))
        elif tipo == "cotizacion_enviada":
            if hecho.fuente == "canal_externo" and not datos.get("autorizacion"):
                ofertas[entidad] = hecho
                yield Caso("descuentos", "enviada", entidad, hecho)
            else:
                ofertas.pop(entidad, None)
        elif tipo in {"cotizacion_aceptada", "cotizacion_vencida"}:
            oferta = ofertas.get(entidad)
            if oferta and oferta.datos["version"] == datos["version"]:
                yield Caso("descuentos", tipo.removeprefix("cotizacion_"), entidad, hecho, (oferta,))
        elif tipo == "venta_facturada":
            pedido = datos["pedido_id"]
            oferta = ofertas.get(pedido)
            if oferta:
                yield Caso("descuentos", "facturada", pedido, hecho, (oferta,))
            costo = costos.get(datos["sku"])
            if costo and costo.datos["costo_unitario_cop"] == datos["costo_unitario_cop"]:
                yield Caso("margen", "costo_en_venta", entidad, hecho, (costo,))
            if datos["neto_cop"] < datos["costo_unitario_cop"] * datos["cantidad"]:
                yield Caso("bajo-costo", "perdida", entidad, hecho)
        elif tipo == "costo_actualizado":
            costos[entidad] = hecho
        elif tipo == "lista_actualizada":
            costos.pop(entidad, None)
        elif tipo == "confirmacion_pendiente":
            if datos["motivo"] == "stock":
                yield Caso("stock", "pendiente_stock", entidad, hecho)
            elif datos["motivo"] == "condicion_financiera":
                yield Caso("mora", "pendiente_financiero", entidad, hecho)
        elif tipo == "factura_vencida":
            vencidas.add(entidad)
            yield Caso("mora", "vencimiento", entidad, hecho)
        elif tipo == "tramo_mora_alcanzado":
            vencidas.add(entidad)
            yield Caso("mora", "tramo", entidad, hecho)
        elif tipo == "pago_verificado" and entidad in vencidas:
            yield Caso("mora", "pago", entidad, hecho)
        elif tipo == "bloqueo_despacho_aplicado":
            yield Caso("mora", "bloqueo", entidad, hecho)
        elif tipo == "bloqueo_despacho_levantado":
            yield Caso("mora", "levantamiento", entidad, hecho)
        elif tipo == "oc_vencida":
            ordenes_vencidas.add(entidad)
            yield Caso("stock", "orden_vencida", entidad, hecho)
        elif tipo == "recepcion_registrada":
            if datos["pendientes"] > 0:
                yield Caso("stock", "recepcion_parcial", entidad, hecho)
            elif entidad in ordenes_vencidas:
                yield Caso("stock", "recepcion_completa", entidad, hecho)
