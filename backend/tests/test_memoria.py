"""Memoria de decisiones: precedentes de casos parecidos e historial por acción para el Analista y el Estratega."""
from datetime import date

from agentes.memoria import memoria, texto
from contratos.alerta import EstadoAlerta, TipoAlerta
from contratos.api import VerificacionResultado
from contratos.paquete import DecisionHumana
from plataforma.app import almacen
from tests.falsos import guion_ok
from tests.test_grafo import _correr

GERENCIA = {"usuario": "cfo", "rol": "gerencia"}


def _copia(alert_id, entidad=None, tipo=None):
    alerta = almacen.alertas["A-0001"].model_copy(deep=True)
    alerta.alert_id = alert_id
    if entidad:
        alerta.entidad.entidad_id = entidad
    if tipo:
        alerta.tipo = tipo
    almacen.alertas[alert_id] = alerta
    return alerta


def _decision(alert_id, recomendada, **datos):
    almacen.decisiones.append({'alert_id': alert_id, 'fecha_simulada': '2026-09-01', 'accion_recomendada': recomendada,
                               **DecisionHumana(version_paquete=1, **GERENCIA, **datos).model_dump(mode='json')})


def _sembrar():
    _copia("A-0901")
    _copia("A-0902", entidad="C0777")
    _copia("A-0903", tipo=TipoAlerta.cliente_en_fuga)
    almacen.decisiones.append({'alert_id': 'A-0901', 'fecha_simulada': '2026-08-01', 'decision': 'editar',
                               'accion_id': 'pedidos_solo_contado', 'accion_recomendada': 'pedidos_solo_contado',
                               'parametros_anteriores': {'nota': '', 'plazo_dias': 2},
                               'parametros': {'nota': 'Llamar antes', 'plazo_dias': 5}, **GERENCIA})
    _decision("A-0901", "pedidos_solo_contado", decision="aprobar", accion_id="pedidos_solo_contado")
    _decision("A-0902", "bloqueo_despachos", decision="rechazar", motivo_categoria="accion_desproporcionada",
              motivo="Es un cliente estratégico con acuerdo verbal")
    _decision("A-0903", "contacto_diagnostico", decision="rechazar", motivo="No aplica a este tipo de alerta")
    almacen.verificaciones["A-0901"] = [VerificacionResultado(
        horizonte_dias=30, fecha_ejecucion=date(2026, 8, 1), fecha_revision=date(2026, 8, 31), resultado='resuelta',
        etiqueta='pagó', problema_activo=False, resumen='Pagó lo vencido', metricas=[])]


def test_precedentes_ordenados_por_cercania_con_motivo_cambios_y_resultado():
    _sembrar()
    precedentes, historial = memoria(almacen, almacen.alertas["A-0001"])
    assert [p.alert_id for p in precedentes] == ["A-0901", "A-0902"]
    editada, rechazada = precedentes
    assert editada.cercania == "misma_entidad" and editada.decision == "editada"
    assert editada.cambios == "nota: '' → 'Llamar antes'; plazo_dias: 2 → 5"
    assert editada.resultado == "resuelta a 30 días (pagó)"
    assert rechazada.cercania == "mismo_tipo" and rechazada.motivo_categoria == "accion_desproporcionada"
    por_accion = {h.accion_id: h for h in historial}
    assert por_accion["pedidos_solo_contado"].model_dump(exclude={'accion_id'}) == {
        'recomendada': 1, 'aprobada': 1, 'editada': 1, 'rechazada': 0, 'resuelta': 1, 'sin_resolver': 0}
    assert por_accion["bloqueo_despachos"].rechazada == 1 and "contacto_diagnostico" not in por_accion
    bloque = texto(precedentes, historial)
    assert "la acción era desproporcionada: <motivo>Es un cliente estratégico" in bloque
    assert "<cambios>nota" in bloque and "Resultado: resuelta a 30 días (pagó)" in bloque


def test_sin_decisiones_previas_lo_dice():
    assert texto([], []) == 'No hay decisiones previas de la gerencia en casos parecidos.'


def test_rechazo_sin_categoria_se_cuenta_como_otro():
    _copia("A-0904", entidad="C0888")
    _decision("A-0904", "revisar_cupo", decision="rechazar", motivo="No me convence la propuesta")
    precedentes, _ = memoria(almacen, almacen.alertas["A-0001"])
    assert precedentes[0].motivo_categoria == "otro" and "otro motivo" in texto(precedentes)


def test_la_memoria_llega_al_analista_al_estratega_y_al_paquete():
    _sembrar()
    _, claude = _correr(guion_ok())
    analista = claude.llamadas[0]["mensajes"][0]["content"]
    estratega = next(l for l in claude.llamadas if l["esquema"] == "RedaccionEstratega")["mensajes"][0]["content"]
    assert "A-0902" in analista and "Historial de cada acción" not in analista
    assert "Historial de cada acción" in estratega and "bloqueo_despachos: recomendada 1" in estratega
    paquete = almacen.paquetes["A-0001"]
    assert [p.alert_id for p in paquete.precedentes] == ["A-0901", "A-0902"]
    assert {h.accion_id for h in paquete.historial_acciones} == {"pedidos_solo_contado", "bloqueo_despachos"}
    assert almacen.alertas["A-0001"].estado == EstadoAlerta.propuesta


def test_la_decision_guarda_lo_recomendado_y_la_categoria():
    _, _ = _correr(guion_ok())
    almacen.decidir("A-0001", DecisionHumana(decision="rechazar", motivo="El cliente ya pagó por transferencia",
                                             motivo_categoria="ya_gestionado", version_paquete=1, **GERENCIA))
    registro = almacen.decisiones[-1]
    assert registro["accion_recomendada"] == "pedidos_solo_contado" and registro["motivo_categoria"] == "ya_gestionado"
