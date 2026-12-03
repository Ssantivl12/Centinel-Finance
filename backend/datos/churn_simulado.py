"""Datos sintéticos fechados y evaluación de la evidencia para la simulación."""

from datetime import date, timedelta

from conocimiento.catalogo import PoliticaInvalida, politicas_para
from contratos.churn_simulado import (
    CasoChurnSimulado, CondicionPago, ConstanciaCarteraChurn, ConstanciaComprasChurn,
    DiagnosticoChurnSimulado, Disponibilidad, EscenarioChurn, EvidenciaChurn,
    Intervencion, SenalAusenciaSimulada,
)
from datos.clientes import Snapshot

INICIO_PEDIDOS = date(2026, 3, 2)
VENCIMIENTO_FACTURA = date(2026, 4, 10)
INICIO_FALTANTE = date(2026, 5, 11)
FECHA_PAGO = date(2026, 5, 9)
REGISTRO_PAGO = date(2026, 5, 27)
RECEPCION = date(2026, 5, 28)


def detectar_ausencia(escenario: EscenarioChurn, corte: date) -> SenalAusenciaSimulada | None:
    return evaluar_cadencia_semanal(f"CLIENTE-SIM-{escenario}", INICIO_PEDIDOS, corte, f"PEDIDOS-SIM-{escenario}")


def evaluar_cadencia_semanal(cliente: str, inicio: date, corte: date,
                             referencia: str) -> SenalAusenciaSimulada | None:
    pedidos = [
        {"cliente_id": cliente, "fecha": inicio + timedelta(weeks=i), "estado": "Facturado"}
        for i in range(10)
    ]
    snapshot = Snapshot(corte, pedidos, [], [{"cliente_id": cliente, "fecha_alta": inicio}])
    actividad = snapshot.actividad(cliente)
    if not actividad["incumple_regla_cadencia"]:
        return None
    ultima = actividad["ultima_compra"]
    intervalo = actividad["intervalo_prom_dias"]
    return SenalAusenciaSimulada(
        corte=corte, pedidos=actividad["pedidos"], intervalo_dias=intervalo, ultima_compra=ultima,
        recompra_esperada=ultima + timedelta(days=intervalo), dias_sin_comprar=actividad["dias_sin_comprar"],
        referencia=referencia,
    )


def evidencia_inicial(caso: CasoChurnSimulado, hoy: date) -> list[EvidenciaChurn]:
    if caso.escenario == "A":
        cartera = ConstanciaCarteraChurn(
            referencia="FACTURA-SIM-A", fecha_efectiva=VENCIMIENTO_FACTURA, fecha_registro=VENCIMIENTO_FACTURA,
            estado="factura_abierta", factura_id="FACTURA-SIM-A", vencimiento=VENCIMIENTO_FACTURA,
            saldo_vencido_cop=240_000,
        )
    else:
        disponible = caso.variante != "cartera_no_disponible"
        cartera = ConstanciaCarteraChurn(
            referencia=f"CARTERA-SIM-{caso.escenario}", fecha_efectiva=hoy, fecha_registro=hoy,
            estado="sin_saldo_vencido" if disponible else "no_disponible",
            saldo_vencido_cop=0 if disponible else None,
        )
    if caso.escenario == "B":
        compras = ConstanciaComprasChurn(
            referencia="FALTANTE-SIM-B", fecha_efectiva=INICIO_FALTANTE, fecha_registro=INICIO_FALTANTE,
            estado="faltante", sku=caso.sku_habitual, unidades_disponibles=0, llegada_estimada=RECEPCION,
            bodega_id="BODEGA-SIM-2" if caso.variante == "otra_bodega" else caso.bodega_id,
        )
    else:
        compras = ConstanciaComprasChurn(
            referencia=f"STOCK-SIM-{caso.escenario}", fecha_efectiva=hoy, fecha_registro=hoy,
            estado="sin_faltante_detectado", sku=caso.sku_habitual, bodega_id=caso.bodega_id,
            unidades_disponibles=20,
        )
    return [cartera, compras]


def evaluar_contexto(caso: CasoChurnSimulado, corte: date) -> DiagnosticoChurnSimulado:
    cartera = next(e for e in reversed(caso.evidencia) if isinstance(e, ConstanciaCarteraChurn))
    compras = next(e for e in reversed(caso.evidencia) if isinstance(e, ConstanciaComprasChurn))
    condicion: CondicionPago = "sin_restriccion_por_mora"
    desde = regla = dias = None
    if cartera.estado == "no_disponible":
        condicion = "indeterminada"
    elif cartera.estado == "factura_abierta":
        dias = (corte - cartera.vencimiento).days
        tramos = {regla.id: regla for regla in politicas_para("mora", corte)}
        contado = tramos.get("FIN-POL-004-SEG-31-60")
        bloqueo = tramos.get("FIN-POL-004-SEG-MAS-60")
        if contado is None or bloqueo is None:
            raise PoliticaInvalida("Faltan los tramos aplicables de FIN-POL-004")
        minimo_contado = contado.metadata["dias_vencidos_min"]
        maximo_contado = contado.metadata["dias_vencidos_max"]
        maximo_sin_bloqueo = bloqueo.metadata["dias_vencidos_mayor_a"]
        if (any(type(valor) is not int for valor in (minimo_contado, maximo_contado, maximo_sin_bloqueo))
                or not 0 < minimo_contado <= maximo_contado == maximo_sin_bloqueo):
            raise PoliticaInvalida("Tramos de contado y bloqueo inconsistentes")
        if dias > maximo_sin_bloqueo:
            condicion, regla = "despacho_bloqueado", bloqueo
            desde = cartera.vencimiento + timedelta(days=maximo_sin_bloqueo + 1)
        elif minimo_contado <= dias <= maximo_contado:
            condicion, regla = "solo_contado", contado
            desde = cartera.vencimiento + timedelta(days=minimo_contado)
        if desde is not None:
            desde = max(desde, regla.vigente_desde)

    disponibilidad: Disponibilidad = "sin_faltante_detectado"
    if compras.bodega_id != caso.bodega_id or compras.sku != caso.sku_habitual:
        disponibilidad = "bodega_por_verificar"
    elif compras.estado == "faltante":
        disponibilidad = "faltante"
    elif compras.estado == "recepcion_confirmada":
        disponibilidad = "confirmada"

    intervencion: Intervencion = "contacto_diagnostico"
    instruccion = "Confirmar calendario, necesidades y posibles compras por otro canal."
    if condicion == "indeterminada":
        instruccion += " Verificar la condición de pago con Cartera antes de preparar una oferta."
    elif condicion == "solo_contado":
        intervencion = "contactar_sujeto_a_condicion_de_pago"
        instruccion = "Preguntar si la condición de pago afectó la recompra y si puede operar de contado."
    elif condicion == "despacho_bloqueado":
        intervencion = "contactar_sujeto_a_condicion_de_pago"
        instruccion = "Realizar contacto diagnóstico y coordinar con Cartera por el bloqueo de despachos."
    elif disponibilidad in ("faltante", "bodega_por_verificar", "confirmada"):
        intervencion = "verificar_disponibilidad"
        instruccion = {
            "faltante": "Solicitar a Compras cantidad y fecha confirmadas. Verificar si un sustituto satisface la necesidad.",
            "bodega_por_verificar": "Confirmar qué bodega atendía al cliente antes de relacionar el faltante con la ausencia.",
            "confirmada": "Confirmar la cantidad requerida y contrastarla con las unidades recibidas.",
        }[disponibilidad]

    return DiagnosticoChurnSimulado(
        corte=corte, condicion_pago=condicion, dias_vencidos=dias, condicion_desde=desde,
        politica_id=regla.id if regla else None, politica_version=regla.version if regla else None,
        disponibilidad=disponibilidad, referencias=[cartera.referencia, compras.referencia],
        intervencion=intervencion, instruccion=instruccion,
    )
