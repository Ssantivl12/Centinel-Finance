"""Selección de consultas y recomendaciones de solo lectura."""

from .casos import TITULOS
from .contratos import Consulta


VERSION_POLITICA = "1.0.0"

CONSULTAS = {
    Consulta.PEDIDO: "Revisar el historial del pedido",
    Consulta.FINANZAS: "Consultar los registros de Cartera",
    Consulta.ABASTECIMIENTO: "Consultar los registros de Bodega",
    Consulta.COSTO_Y_LISTA: "Contrastar el costo con el registro de precios",
}

PRIMERA_CONSULTA = {
    "descuentos": Consulta.PEDIDO,
    "fuga": Consulta.FINANZAS,
    "mora": Consulta.FINANZAS,
    "stock": Consulta.ABASTECIMIENTO,
    "margen": Consulta.COSTO_Y_LISTA,
}

PENDIENTES = {
    "pendiente_financiero": Consulta.PEDIDO,
    "pendiente_stock": Consulta.PEDIDO,
}


def siguiente_consulta(caso, observaciones):
    if not observaciones:
        return PENDIENTES.get(caso.senal, PRIMERA_CONSULTA.get(caso.flujo))
    if caso.flujo == "fuga" and Consulta.ABASTECIMIENTO not in observaciones:
        if not any(hecho.tipo == "bloqueo_despacho_aplicado" for hecho in observaciones[Consulta.FINANZAS]):
            return Consulta.ABASTECIMIENTO
    return None


RECOMENDACIONES = {
    "enviada": "Supervisión Comercial revisa las condiciones de la oferta ya enviada.",
    "aceptada": "Supervisión Comercial revisa la versión aceptada y, si hace falta corregirla, prepara una nueva propuesta.",
    "vencida": "Comercial puede preparar una nueva cotización con condiciones vigentes.",
    "facturada": "Supervisión Comercial verifica el descuento registrado en la factura y decide el seguimiento.",
    "vencimiento": "Cartera comprueba el saldo y decide si requiere seguimiento.",
    "tramo": "Cartera revisa la condición de pago aplicable a partir del tramo registrado.",
    "pendiente_financiero": "Cartera revisa la condición financiera antes de que Comercial confirme el pedido.",
    "bloqueo": "Cartera revisa la factura vinculada. Dirección Financiera decide cualquier levantamiento.",
    "pago": "Cartera verifica si el pago sanea toda la mora. El levantamiento requiere un registro propio.",
    "levantamiento": "Logística valida el estado del pedido antes de reprogramar el despacho.",
    "orden_vencida": "Compras verifica la fecha del saldo pendiente con el proveedor.",
    "recepcion_parcial": "Bodega confirma las unidades recibidas y Compras da seguimiento al saldo.",
    "recepcion_completa": "Bodega comprueba las unidades recibidas antes de reasignarlas.",
    "pendiente_stock": "Bodega verifica la disponibilidad y Comercial coordina los plazos con el cliente.",
    "costo_en_venta": "Comercial y Gerencia revisan la lista y el efecto del costo sobre el margen.",
    "perdida": "Gerencia revisa el informe de pérdida facturada y registra su acuse en el flujo correspondiente.",
}


def concluir(caso, observaciones):
    """Devuelve código de resultado, resumen y siguiente paso de una lista cerrada."""
    if caso.flujo == "fuga":
        finanzas = observaciones.get(Consulta.FINANZAS, ())
        stock = observaciones.get(Consulta.ABASTECIMIENTO, ())
        if finanzas and stock:
            return ("indicios_varios", "Hay pendientes financieros y de stock. La causa de la pausa sigue abierta.",
                    "Comercial contrasta ambas señales con Cartera y Bodega antes de contactar al cliente.")
        if finanzas:
            return ("indicio_financiero", "Cartera registra una restricción que podría estar relacionada con la pausa.",
                    "Comercial verifica la condición con Cartera antes de decidir el contacto.")
        if stock:
            return ("indicio_stock", "Bodega registra un pedido pendiente por stock. La causa de la pausa sigue abierta.",
                    "Comercial verifica la disponibilidad con Bodega antes de decidir el contacto.")
        return ("causa_abierta", "El cliente superó su pausa habitual. La causa sigue abierta.",
                "Comercial consulta el motivo con el cliente.")
    return caso.senal, TITULOS[caso.senal] + ".", RECOMENDACIONES[caso.senal]
