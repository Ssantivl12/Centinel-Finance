"""Saldo, antigüedad y comportamiento verificable al corte de la simulación."""

from dataclasses import dataclass
from datetime import date, timedelta

from conocimiento.catalogo import FragmentoPolitica, PoliticaInvalida, politicas_para
from contratos.cartera_simulada import (
    AvisoCarteraSimulada, CasoCarteraSimulada, CondicionCartera, DatosPagoCartera, EpisodioCarteraSimulada,
    EstadoFinancieroSimulado, FacturaSimulada, PagoCarteraSimulada,
)

DIAS_OBSERVACION = 30
DIAS_REVISION = 60
FACTURAS_PUNTUALES = 2


@dataclass(frozen=True)
class ReglasCarteraSimulada:
    contado: FragmentoPolitica
    bloqueo: FragmentoPolitica
    alerta: FragmentoPolitica
    minimo_contado: int
    maximo_contado: int
    aumento_pago_pct: int


def reglas_cartera(corte: date) -> ReglasCarteraSimulada | None:
    fin = {r.id: r for r in politicas_para("mora", corte) if r.codigo == "FIN-POL-004"}
    if not fin:
        return None
    try:
        contado = fin["FIN-POL-004-SEG-31-60"]
        bloqueo = fin["FIN-POL-004-SEG-MAS-60"]
        alerta = fin["FIN-POL-004-ALERTA-001"]
        minimo = contado.metadata["dias_vencidos_min"]
        maximo = contado.metadata["dias_vencidos_max"]
        maximo_sin_bloqueo = bloqueo.metadata["dias_vencidos_mayor_a"]
        aumento = alerta.metadata["incremento_tiempo_pago_pct_mayor_a"]
    except KeyError as exc:
        raise PoliticaInvalida("FIN-POL-004 incompleta para el simulador de cartera") from exc
    if any(type(v) is not int for v in (minimo, maximo, maximo_sin_bloqueo, aumento)) or not (
        0 < minimo <= maximo == maximo_sin_bloqueo and aumento > 0
    ):
        raise PoliticaInvalida("Tramos o alerta de FIN-POL-004 inválidos")
    return ReglasCarteraSimulada(contado, bloqueo, alerta, minimo, maximo, aumento)


def caso_sintetico(ident: str, hoy: date) -> CasoCarteraSimulada:
    principal = FacturaSimulada(
        factura_id="FACTURA-SIM-A", importe_cop=240_000, emision=date(2026, 3, 11), vencimiento=date(2026, 4, 10),
    )
    caso = CasoCarteraSimulada(
        id=ident, abierto_en=hoy, cupo_cop=500_000, facturas={principal.factura_id: principal},
        facturas_registradas={principal.factura_id: principal.emision},
    )
    for dia in (2, 9, 16):
        emision = date(2026, 1, dia)
        efectivo = emision + timedelta(days=10)
        factura = FacturaSimulada(factura_id=f"HIST-{dia}", importe_cop=100_000, emision=emision,
                                   vencimiento=emision + timedelta(days=30))
        pago = DatosPagoCartera(pago_id=f"PAGO-HIST-{dia}", factura_id=factura.factura_id, importe_cop=100_000,
                               fecha_efectiva=efectivo)
        caso.facturas[factura.factura_id] = factura
        caso.facturas_registradas[factura.factura_id] = emision
        caso.pagos[pago.pago_id] = PagoCarteraSimulada(
            datos=pago, informado_en=efectivo, verificado_en=efectivo, verificado_por="cartera.demo",
        )
    return caso


def fuente_disponible(caso: CasoCarteraSimulada, conocido_en: date) -> bool:
    ultima = max((dia for dia in caso.disponibilidad if dia <= conocido_en), default=None)
    return ultima is None or caso.disponibilidad[ultima]


def pagos_visibles(caso: CasoCarteraSimulada, corte: date, conocido_en: date) -> list[DatosPagoCartera]:
    return [p.datos for p in caso.pagos.values()
            if p.verificado_en is not None and p.verificado_en <= conocido_en and p.datos.fecha_efectiva <= corte]


def evaluar_cartera(caso: CasoCarteraSimulada, corte: date, conocido_en: date,
                    reglas: ReglasCarteraSimulada | None) -> EstadoFinancieroSimulado:
    if reglas is None or not fuente_disponible(caso, conocido_en):
        return EstadoFinancieroSimulado(corte=corte, conocido_en=conocido_en, condicion="indeterminada",
                                       cupo_cop=caso.cupo_cop)
    pagos = pagos_visibles(caso, corte, conocido_en)
    saldos = {}
    vencidas = []
    for fid, factura in caso.facturas.items():
        if factura.emision > corte or caso.facturas_registradas[fid] > conocido_en:
            continue
        saldo = factura.importe_cop - sum(p.importe_cop for p in pagos if p.factura_id == fid)
        if saldo > 0:
            saldos[fid] = saldo
            if factura.vencimiento < corte:
                vencidas.append(factura)
    vencidas.sort(key=lambda f: (f.vencimiento, f.factura_id))
    vencimiento = vencidas[0].vencimiento if vencidas else corte
    dias = (corte - vencimiento).days
    condicion: CondicionCartera = "sin_restriccion_por_mora"
    regla, desde = None, None
    if dias > reglas.maximo_contado:
        condicion, regla = "despacho_bloqueado", reglas.bloqueo
        desde = vencimiento + timedelta(days=reglas.maximo_contado + 1)
    elif dias >= reglas.minimo_contado:
        condicion, regla = "solo_contado", reglas.contado
        desde = vencimiento + timedelta(days=reglas.minimo_contado)
    return EstadoFinancieroSimulado(
        corte=corte, conocido_en=conocido_en, condicion=condicion, saldo_abierto_cop=sum(saldos.values()),
        saldo_vencido_cop=sum(saldos[f.factura_id] for f in vencidas), dias_vencidos=dias,
        desde=max(desde, regla.vigente_desde) if regla and desde else None, cupo_cop=caso.cupo_cop,
        facturas_vencidas=[f.factura_id for f in vencidas], pagos_verificados=sorted(p.pago_id for p in pagos),
        politica_id=regla.id if regla else reglas.contado.codigo, politica_version=reglas.contado.version,
    )


def acredita_tramo_alto(caso: CasoCarteraSimulada, episodio: EpisodioCarteraSimulada,
                        corte: date, reglas: ReglasCarteraSimulada) -> bool:
    """Revalida el fundamento histórico con los pagos verificados que se conocen hoy."""
    pagos = pagos_visibles(caso, corte, corte)
    for fid, factura in caso.facturas.items():
        desde = max(episodio.tramo_alto_desde, factura.vencimiento + timedelta(days=reglas.minimo_contado))
        if desde > corte or caso.facturas_registradas[fid] > corte:
            continue
        aplicado = sum(p.importe_cop for p in pagos if p.factura_id == fid and p.fecha_efectiva < desde)
        if aplicado < factura.importe_cop:
            return True
    return False


def facturas_liquidadas(caso: CasoCarteraSimulada, hoy: date) -> list[tuple[FacturaSimulada, date]]:
    pagos = pagos_visibles(caso, hoy, hoy)
    liquidadas = []
    for factura in caso.facturas.values():
        aplicados = [p for p in pagos if p.factura_id == factura.factura_id]
        if aplicados and sum(p.importe_cop for p in aplicados) == factura.importe_cop:
            liquidadas.append((factura, max(p.fecha_efectiva for p in aplicados)))
    return liquidadas


def detectar_pago_mas_lento(liquidadas: list[tuple[FacturaSimulada, date]], episodio: EpisodioCarteraSimulada,
                            hoy: date, umbral: int) -> AvisoCarteraSimulada | None:
    anteriores, recientes = {}, {}
    for factura, liquidacion in liquidadas:
        plazo = (factura.vencimiento - factura.emision).days
        dias = (liquidacion - factura.emision).days
        if liquidacion < episodio.tramo_alto_desde and liquidacion <= factura.vencimiento:
            anteriores.setdefault(plazo, []).append(dias)
        elif episodio.observacion_desde < factura.vencimiento and episodio.observacion_desde <= liquidacion <= factura.vencimiento:
            recientes.setdefault(plazo, []).append((factura.factura_id, dias))
    for plazo, facturas in recientes.items():
        base = anteriores.get(plazo, [])
        if len(base) < FACTURAS_PUNTUALES or len(facturas) < FACTURAS_PUNTUALES or sum(base) == 0:
            continue
        dias_recientes = sum(dias for _, dias in facturas)
        if 100 * dias_recientes * len(base) > (100 + umbral) * sum(base) * len(facturas):
            return AvisoCarteraSimulada(
                tipo="pago_mas_lento", fecha=hoy, ciclo=episodio.ciclo_observacion,
                facturas=sorted(fid for fid, _ in facturas), promedio_base_dias=sum(base) / len(base),
                promedio_reciente_dias=dias_recientes / len(facturas),
            )
    return None
