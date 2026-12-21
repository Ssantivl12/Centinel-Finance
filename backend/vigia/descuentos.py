"""Detector de descuentos fuera de política: una alerta por vendedor y semana que no pasa el control.

El resultado sale de COM-POL-002 sin modelo. La evaluación de beneficio la hacen después los agentes
y solo acompaña el expediente que recibe el gerente.
"""
import hashlib
from datetime import date, datetime, timedelta, timezone

from contratos.alerta import (Alerta, CambioEstado, Confianza, Detector, Entidad, Impacto, Metrica,
                              PoliticaRef)
from datos.descuentos import control_semanal, evidencia_vendedor, semana_cerrada

DETECTOR = Detector(detector_id='control_descuentos', detector_version='1.0')


def id_alerta(vendedor: str, inicio: date) -> str:
    return f"D-{hashlib.sha256(f'descuentos:{vendedor}:{inicio}'.encode()).hexdigest()[:12]}"


def semana_de(alerta: Alerta) -> date:
    """Domingo que cierra la semana revisada; el episodio es descuentos:<vendedor>:<lunes>."""
    return date.fromisoformat(alerta.episodio.rsplit(':', 1)[-1])+timedelta(days=6)


def _alerta(fila, control, consultas, snapshot, ahora):
    vendedor = fila['vendedor_id']; inicio = control['semana_inicio']; fin = control['semana_fin']
    episodio = f'descuentos:{vendedor}:{inicio}'
    control_q = consultas[0]
    titulo = (f"{vendedor} no pasa el control de descuentos de la semana del {inicio:%d/%m} al {fin:%d/%m}: "
              f"{fila['lineas_fuera_politica']} {'línea' if fila['lineas_fuera_politica'] == 1 else 'líneas'} fuera de política")
    if fila['semanas_consecutivas_no_pasa'] >= 2:
        titulo += f" ({fila['semanas_consecutivas_no_pasa']} semanas seguidas)"
    referencias = [PoliticaRef(codigo='COM-POL-002', seccion=s)
                   for s in ('Topes de descuento por segmento', 'Aprobación especial', 'Monitoreo')]
    if fila['lineas_bajo_costo']:
        referencias.append(PoliticaRef(codigo='COM-POL-002', seccion='Prohibiciones'))
    metricas = [
        Metrica(nombre='lineas_fuera_politica', valor=fila['lineas_fuera_politica'], unidad='líneas',
                umbral='más de 0: no pasa', query_id=control_q.query_id),
        Metrica(nombre='semanas_consecutivas_no_pasa', valor=fila['semanas_consecutivas_no_pasa'], unidad='semanas',
                umbral=f"{control['umbral_semanas_consecutivas']} o más: pierde la facultad de cotizar sin revisión previa",
                query_id=control_q.query_id),
        Metrica(nombre='descuento_max_pct', valor=fila['descuento_max_pct'], unidad='%', query_id=control_q.query_id),
        Metrica(nombre='lineas_bajo_costo', valor=fila['lineas_bajo_costo'], unidad='líneas', query_id=control_q.query_id)]
    return Alerta(
        alert_id=id_alerta(vendedor, inicio), tipo='descuento_fuera_politica',
        entidad=Entidad(tipo_entidad='vendedor', entidad_id=vendedor, etiqueta=f"Vendedor {vendedor} · {fila['region']}"),
        clave_causa=f'vendedor:{vendedor}', episodio=episodio, titulo=titulo,
        severidad='alta' if fila['pierde_facultad_cotizar'] or fila['lineas_bajo_costo'] else 'media',
        bandeja='bandeja',
        impacto=Impacto(monto_cop=fila['exceso_descuento_cop'], tipo_impacto='en_riesgo',
                        formula_id='exceso_descuento_sobre_tope_semana', query_ids=[control_q.query_id], horizonte_dias=7,
                        supuestos=['Margen cedido por encima del tope aplicable en la semana revisada.',
                                   'No es pérdida neta: no se sabe si la venta habría ocurrido sin ese descuento.'],
                        exposicion_id=f'descuentos:{vendedor}:{inicio}'),
        confianza=Confianza(nivel='alta', naturaleza='regla_de_politica',
                            motivo='Cada línea se compara con COM-POL-002; no juzga intención ni beneficio.'),
        metricas=metricas, evidence_refs=[q.query_id for q in consultas], politica_refs=referencias,
        detector=DETECTOR, fecha_simulada=snapshot.corte, estado='nueva',
        historial_estados=[CambioEstado(estado='nueva', actor='vigia', en=ahora)], creada_en=ahora,
        data_version=snapshot.version)


def barrer(almacen, snapshot) -> list[str]:
    """Revisa una vez la última semana cerrada. Las semanas ya revisadas no se recalculan."""
    fin = str(semana_cerrada(snapshot.corte)[1])
    for evento in reversed(almacen.bitacora):
        if evento.tipo == 'simulacion_reiniciada':
            break
        if evento.tipo == 'control_descuentos_semanal' and evento.datos.get('semana_fin') == fin:
            return []
    control = control_semanal(snapshot)
    if control is None:
        return []
    nuevas, no_pasan = [], []
    ahora = datetime.now(timezone.utc)
    for fila in control['vendedores']:
        if fila['resultado'] == 'PASA':
            continue
        no_pasan.append(fila['vendedor_id'])
        consultas = evidencia_vendedor(snapshot, fila['vendedor_id'], control['semana_fin'])
        alerta = _alerta(fila, control, consultas, snapshot, ahora)
        if alerta.alert_id in almacen.alertas:
            continue
        for q in consultas:
            almacen.consultas[q.query_id] = q
        alerta.relacionadas = sorted(a.alert_id for a in almacen.alertas.values()
                                     if a.tipo == alerta.tipo and a.entidad.entidad_id == alerta.entidad.entidad_id)
        almacen.alertas[alerta.alert_id] = alerta
        nuevas.append(alerta.alert_id)
        almacen.registrar('alerta_detectada', alerta.alert_id, {'tipo': str(alerta.tipo), 'episodio': alerta.episodio})
    almacen.registrar('control_descuentos_semanal', None, {
        'semana_inicio': str(control['semana_inicio']), 'semana_fin': fin, 'politica': control['politica'],
        'vendedores': len(control['vendedores']), 'no_pasan': no_pasan})
    return nuevas
