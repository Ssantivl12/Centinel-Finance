"""Datos fechados y hechos externos de las corridas manuales de retención."""

from datetime import date, timedelta

from contratos.cartera_simulada import (
    CasoCarteraSimulada, DatosPagoCartera, FacturaSimulada, PagoCarteraSimulada,
)
from contratos.retencion_simulada import CasoRetencion, VarianteRetencion, VentanaRetencion
from datos.cartera_simulada import evaluar_cartera, reglas_cartera
from datos.quiebre_simulado import INICIO as APERTURA_OC, instante

INICIO_RETENCION = instante(0, 9)
RESPUESTA_CARTERA = instante(2, 10, 15)
FACTURA_ID = "FAC-RET-01"
PAGO_ID = "PAGO-RET-01"
PEDIDO_ID = "PED-01"
CUPO_COP = 500_000
SALDO_INICIAL_COP = 240_000
LISTA_COP = 200_000
COSTO_COP = 140_000

VENTANA_ORIGINAL = VentanaRetencion(
    cotizar_antes_de=instante(2, 11), aceptar_antes_de=instante(2, 11, 45),
    confirmar_antes_de=instante(2, 12), entrega_solicitada=instante(3, 10),
)
VENTANA_RECUPERACION = VentanaRetencion(
    cotizar_antes_de=instante(3, 14), aceptar_antes_de=instante(3, 14, 45),
    confirmar_antes_de=instante(3, 15), entrega_solicitada=instante(4, 10),
)


def hitos(variante: VarianteRetencion):
    calendario = [(APERTURA_OC, "oc_retrasada")]
    if variante == "observar_retomar":
        calendario.append((instante(1, 10), "necesidad_entrante"))
    if variante == "mora_61":
        calendario.extend([(instante(1, 10, 15), "cartera_acreditada"),
                           (instante(2, 0), "corte_financiero")])
    if variante != "cartera_sin_respuesta":
        calendario.append((RESPUESTA_CARTERA, "cartera_acreditada"))
    else:
        calendario.append((instante(2, 12, 5), "cartera_acreditada"))
    if variante in ("pago_tardio", "pago_fuera_de_ventana"):
        verificacion = instante(2, 11, 40) if variante == "pago_tardio" else instante(2, 12, 5)
        calendario.extend([(instante(2, 9, 45), "pago_informado"), (verificacion, "pago_verificado")])
    if variante == "mora_61":
        calendario.append((instante(2, 11, 35), "pago_verificado"))
    if variante == "stock_antes":
        calendario.append((instante(2, 11, 25), "stock_corregido"))
    if variante == "stock_despues":
        calendario.append((instante(2, 11, 35), "stock_corregido"))
    return sorted(calendario)


def fecha_pago(caso: CasoRetencion) -> date:
    return caso.reloj.date() if caso.variante == "mora_61" else date(2026, 7, 13)


def condicion_al_corte(caso: CasoRetencion):
    hoy = caso.reloj.date()
    vencimiento = date(2026, 6, 28) if caso.variante == "mora_61" else date(2026, 7, 15)
    factura = FacturaSimulada(factura_id=FACTURA_ID, importe_cop=SALDO_INICIAL_COP,
                              emision=vencimiento - timedelta(days=30), vencimiento=vencimiento)
    cartera = CasoCarteraSimulada(
        id=caso.id, abierto_en=INICIO_RETENCION.date(), cupo_cop=CUPO_COP,
        facturas={FACTURA_ID: factura}, facturas_registradas={FACTURA_ID: factura.emision},
    )
    if caso.pago_verificado_en:
        verificado = caso.pago_verificado_en.date()
        efectivo = verificado if caso.variante == "mora_61" else fecha_pago(caso)
        datos = DatosPagoCartera(pago_id=PAGO_ID, factura_id=FACTURA_ID, importe_cop=SALDO_INICIAL_COP,
                                fecha_efectiva=efectivo)
        informado = caso.pago_informado_en.date() if caso.pago_informado_en else verificado
        cartera.pagos[PAGO_ID] = PagoCarteraSimulada(
            datos=datos, informado_en=informado, verificado_en=verificado, verificado_por="cartera.demo",
        )
    return evaluar_cartera(cartera, hoy, hoy, reglas_cartera(hoy))
