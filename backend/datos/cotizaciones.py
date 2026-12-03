"""Aplicación determinista de COM-POL-002 a términos de una cotización simulada."""

from datetime import date
from decimal import Decimal

from contratos.cotizaciones import DatosCotizacion, EvaluacionCotizacion
from datos.descuentos import TOLERANCIA_PP, reglas


def evaluar_cotizacion(datos: DatosCotizacion, fecha: date, autorizada: bool | None, *,
                       observada: bool = False) -> EvaluacionCotizacion:
    politica = reglas(fecha)
    if politica is None:
        return EvaluacionCotizacion(resultado="indeterminada", motivo="Sin política vigente para la fecha del hecho")
    topes = politica.topes.get(datos.segmento)
    if topes is None or datos.lista_cop is None or datos.neto_cop is None or datos.costo_cop is None:
        return EvaluacionCotizacion(
            resultado="indeterminada", motivo="Se requiere segmento con tope vigente, lista, neto y costo",
            politica=politica.ids,
        )

    diferencia = 100 * (datos.lista_cop - datos.neto_cop)
    tolerancia = Decimal(str(TOLERANCIA_PP))
    ordinario, especial = ((Decimal(str(tope)) + tolerancia) * datos.lista_cop for tope in topes)
    if diferencia > especial:
        resultado, motivo = "fuera_de_politica", "El descuento supera el tope especial"
    elif datos.neto_cop < datos.costo_cop:
        resultado = "indeterminada" if observada else "fuera_de_politica"
        motivo = "La excepción por venta bajo costo necesita verificación de Gerencia General"
    elif diferencia <= ordinario or autorizada is True:
        resultado, motivo = "cumple", "El descuento está dentro del tope aplicable"
    elif autorizada is None:
        resultado, motivo = "indeterminada", "Falta verificar si existía aprobación especial previa"
    else:
        resultado, motivo = "requiere_autorizacion", "El descuento requiere aprobación especial previa"

    return EvaluacionCotizacion(resultado=resultado, motivo=motivo,
                               descuento_efectivo_pct=round(diferencia / datos.lista_cop, 4), politica=politica.ids)
