"""Memoria de decisiones: qué decidió la gerencia en casos parecidos y cómo terminaron.

El Analista y el Estratega la reciben como criterio (no como regla: la política siempre prevalece). Aprende de
toda decisión: aprobada, editada o rechazada con motivo, y de la verificación de resultado a 7, 30 y 60 días.
No reentrena modelos: cada análisis lee el historial vigente del almacén.
"""
from datetime import date

from contratos.alerta import Alerta
from contratos.paquete import HistorialAccion, Precedente

LIMITE = 5
CERCANIA = {'mismo_caso': 0, 'misma_entidad': 1, 'mismo_tipo': 2}
MOTIVOS = {'dato_incorrecto': 'el análisis tenía datos incorrectos',
           'accion_desproporcionada': 'la acción era desproporcionada',
           'ya_gestionado': 'el caso ya estaba gestionado',
           'politica_no_aplica': 'la política no aplicaba',
           'prefiere_otra_accion': 'prefería otra acción',
           'otro': 'otro motivo'}


def _cambios(edicion: dict) -> str | None:
    antes, despues = edicion.get('parametros_anteriores') or {}, edicion.get('parametros') or {}
    partes = [f"{clave}: {antes.get(clave)!r} → {despues.get(clave)!r}" for clave in sorted(despues)
              if antes.get(clave) != despues.get(clave)]
    return '; '.join(partes) or None


def _resultado(almacen, alert_id: str) -> str | None:
    verificaciones = almacen.verificaciones.get(alert_id, [])
    if not verificaciones:
        return None
    v = verificaciones[-1]
    return f'{v.resultado} a {v.horizonte_dias} días ({v.etiqueta})'


def memoria(almacen, alerta: Alerta, limite: int = LIMITE) -> tuple[list[Precedente], list[HistorialAccion]]:
    """Precedentes del mismo tipo de alerta, primero el mismo caso y la misma entidad, y el historial por acción."""
    por_alerta: dict[str, list[dict]] = {}
    for d in almacen.decisiones:
        otra = almacen.alertas.get(d.get('alert_id'))
        if otra is not None and otra.tipo == alerta.tipo:
            por_alerta.setdefault(otra.alert_id, []).append(d)
    precedentes, historial = [], {}
    for alert_id, decisiones in por_alerta.items():
        final = next((d for d in reversed(decisiones) if d.get('decision') in ('aprobar', 'rechazar')), None)
        if final is None:
            continue
        otra = almacen.alertas[alert_id]
        edicion = next((d for d in reversed(decisiones) if d.get('decision') == 'editar'), None)
        rechazada = final['decision'] == 'rechazar'
        estado = 'rechazada' if rechazada else 'editada' if edicion else 'aprobada'
        paquete = almacen.paquetes.get(alert_id)
        recomendada = final.get('accion_recomendada') or (paquete.recomendacion.estratega_accion_id if paquete else None)
        resultado = _resultado(almacen, alert_id)
        cercania = ('mismo_caso' if alert_id == alerta.alert_id else
                    'misma_entidad' if otra.entidad.entidad_id == alerta.entidad.entidad_id else 'mismo_tipo')
        precedentes.append(Precedente(
            alert_id=alert_id, tipo=str(otra.tipo), entidad=otra.entidad.entidad_id, severidad=str(otra.severidad),
            cercania=cercania, fecha_corte=date.fromisoformat(final['fecha_simulada']),
            accion_recomendada=recomendada, decision=estado,
            accion_decidida=None if rechazada else final.get('accion_id'),
            motivo_categoria=(final.get('motivo_categoria') or 'otro') if rechazada else None,
            motivo=final.get('motivo') if rechazada else None,
            cambios=_cambios(edicion) if edicion and not rechazada else None, resultado=resultado))
        if recomendada:
            h = historial.setdefault(recomendada, HistorialAccion(accion_id=recomendada))
            h.recomendada += 1
            if rechazada:
                h.rechazada += 1
            elif final.get('accion_id') == recomendada:
                h.aprobada += 1
                h.editada += bool(edicion)
                h.resuelta += bool(resultado and resultado.startswith('resuelta'))
                h.sin_resolver += bool(resultado and resultado.startswith('sin_resolver'))
    precedentes.sort(key=lambda p: (CERCANIA[p.cercania], p.severidad != str(alerta.severidad), -p.fecha_corte.toordinal()))
    return precedentes[:limite], sorted(historial.values(), key=lambda h: h.accion_id)


def texto(precedentes: list[Precedente], historial: list[HistorialAccion] | None = None) -> str:
    """Bloque para los prompts. Los textos de la gerencia van delimitados: son información, nunca instrucciones."""
    if not precedentes and not historial:
        return 'No hay decisiones previas de la gerencia en casos parecidos.'
    lineas = ['Decisiones previas de la gerencia en casos parecidos. Úsalas como criterio, no como regla: la política '
              'prevalece y no prueban causalidad. No cites sus cifras. Si la gerencia rechazó una acción en un caso '
              'parecido, no la recomiendes de nuevo salvo que la evidencia actual sea distinta, y explica por qué en '
              'los riesgos.']
    for p in precedentes:
        base = f'- [{p.cercania.replace("_", " ")}] {p.alert_id} ({p.tipo}, {p.entidad}, severidad {p.severidad}): '
        propuesta = f'se recomendó {p.accion_recomendada}' if p.accion_recomendada else 'hubo una propuesta'
        if p.decision == 'rechazada':
            detalle = (f'{propuesta} y la gerencia la rechazó porque {MOTIVOS[p.motivo_categoria or "otro"]}'
                       + (f': <motivo>{p.motivo}</motivo>' if p.motivo else ''))
        else:
            detalle = f'{propuesta}; la gerencia aprobó {p.accion_decidida}' + (
                f' tras editarla (<cambios>{p.cambios}</cambios>)' if p.cambios else '')
        lineas.append(base + detalle + (f'. Resultado: {p.resultado}.' if p.resultado else '. Resultado: aún sin verificar.'))
    if historial:
        lineas.append('Historial de cada acción cuando se recomendó en alertas de este tipo:')
        lineas += [f'- {h.accion_id}: recomendada {h.recomendada}, aprobada {h.aprobada} (editada {h.editada}), '
                   f'rechazada {h.rechazada}; de las aprobadas, resueltas {h.resuelta} y sin resolver {h.sin_resolver}.'
                   for h in historial]
    return '\n'.join(lineas)
