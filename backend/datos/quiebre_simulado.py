"""Datos y calendario del escenario operativo reproducible de quiebre."""

from datetime import datetime, timedelta, timezone

from contratos.quiebre_simulado import CasoQuiebreSimulado, PedidoId, PedidoQuiebre, RutaQuiebre, VarianteQuiebre

HORA_ESCENARIO = timezone(timedelta(hours=-5))
DIA_CERO = datetime(2026, 8, 26, tzinfo=HORA_ESCENARIO)
VERSION_ESCENARIO = "quiebre-1"


def instante(dia: int, hora: int, minuto: int = 0) -> datetime:
    return DIA_CERO + timedelta(days=dia, hours=hora, minutes=minuto)


INICIO = instante(0, 16)
FIN = instante(4, 23, 59)
VENCE_ALTERNO = instante(1, 15)
LLEGA_ALTERNO = instante(2, 8)

HITOS = (
    (instante(0, 16, 30), "estimacion_proveedor"),
    (instante(1, 9), "recepcion_a"),
    (instante(1, 11), "recepcion_b"),
    (instante(1, 11, 15), "aviso_duplicado"),
    (instante(1, 13), "oferta_alterno"),
    (VENCE_ALTERNO, "vence_oferta"),
    (LLEGA_ALTERNO, "recepcion_alterno"),
    (instante(2, 9, 15), "pedido_competidor"),
    (instante(2, 12), "cierre_ruta"),
    (instante(2, 12, 30), "perdida_ventana"),
    (instante(3, 10), "fin_despacho_original"),
    (instante(3, 13), "traslado"),
    (instante(3, 15), "cierre_ruta_recuperacion"),
    (instante(4, 10), "fin_despacho_recuperacion"),
)


def pedido(pedido_id: PedidoId, solicitado_en: datetime) -> PedidoQuiebre:
    return PedidoQuiebre(id=pedido_id, solicitado_en=solicitado_en, entrega_solicitada=instante(3, 10))


def caso_sintetico(caso_id: str, variante: VarianteQuiebre, politica_version: int,
                   politica_ids: tuple[str, ...]) -> CasoQuiebreSimulado:
    original = RutaQuiebre(id="ruta_original", cierre=instante(2, 12),
                          despacho_desde=instante(2, 14), entrega_desde=instante(3, 10))
    recuperacion = RutaQuiebre(id="ruta_recuperacion", cierre=instante(3, 15),
                              despacho_desde=instante(3, 16), entrega_desde=instante(4, 10))
    return CasoQuiebreSimulado(
        id=caso_id, variante=variante, reloj=INICIO, fecha_esperada_original=INICIO,
        escenario_version=VERSION_ESCENARIO, politica_version=politica_version, politica_ids=politica_ids,
        pedidos={"PED-01": pedido("PED-01", instante(0, 9))},
        rutas={"ruta_original": original, "ruta_recuperacion": recuperacion},
    )
