"""Recorrido real con Claude y Postgres para una alerta (por defecto A-0001). Gasta tokens reales.

Uso desde backend/:  uv run --env-file ../.env python herramientas/probar_analisis.py A-0001
"""

import sys

from contratos.alerta import EstadoAlerta
from plataforma.app import almacen, orquestador


def main(alert_id: str) -> int:
    if orquestador is None:
        print("Compruebe el proveedor de IA, su clave y la fuente de datos en el entorno.")
        return 2
    almacen.cambiar_estado(alert_id, EstadoAlerta.en_analisis, "prueba-manual")
    orquestador.analizar(alert_id)
    print(f"Estado final: {almacen.alertas[alert_id].estado}")
    for evento in almacen.bitacora:
        if evento.tipo in ("error_agente", "evidencia_insuficiente", "decisor_no_disponible"):
            print(f"{evento.tipo}: {evento.datos}")
    paquete = almacen.paquetes.get(alert_id)
    if paquete is None:
        return 1
    print(f"Resumen: {paquete.resumen}")
    for alternativa in paquete.alternativas:
        marca = " (recomendada)" if alternativa.accion_id == paquete.recomendacion.estratega_accion_id else ""
        monto = f"{alternativa.impacto_esperado.monto_cop:,}".replace(",", ".")
        print(f"- {alternativa.accion_id}{marca}: $ {monto} · {alternativa.permitida_por}")
    decisor = paquete.recomendacion.decisor
    print(f"Decisor: {decisor.accion_id if decisor else 'sin respuesta'} · discrepancia: {paquete.recomendacion.discrepancia}")
    print(f"Cifras verificadas: {paquete.verificacion.cifras_verificadas}")
    print(f"Modelos: {', '.join(paquete.trazas.modelos)} · tokens: {paquete.trazas.tokens} · costo: US$ {paquete.trazas.costo_usd}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "A-0001"))
