"""Endpoints de soporte; importar la aplicación dentro del handler evita estado duplicado."""
import logging

import psycopg
from fastapi import APIRouter, HTTPException
from fastapi.sse import EventSourceResponse, ServerSentEvent

from agentes.asistente import Contexto, responder, responder_basico
from agentes.modelos import cliente_modelo
from agentes.errores import FalloAgente
from contratos.chat import SolicitudChat, ConfiguracionDemo, RespuestaChat
from contratos.consumo import ConsumoIA

router=APIRouter()
log=logging.getLogger(__name__)


@router.get('/consumo-ia', response_model=ConsumoIA)
def consumo_ia():
    from plataforma import app as api
    from plataforma.consumo import resumir
    with api.almacen.transaccion():
        return resumir(api.almacen.bitacora, persistente=api.almacen.persistente)


@router.get('/config',response_model=ConfiguracionDemo)
def configuracion():
    return ConfiguracionDemo(reglas={
        'churn':'>3 intervalos entre pedidos no cancelados, mínimo 10 pedidos; comparación sin redondeo.',
        'mora':'SQL compara la mediana de pago (+50%), los tramos de más de 15 días, el sobrecupo con vencido de más de 15 días y la concentración superior al 10% con saldo material.',
        'descuentos':'Control semanal por vendedor conforme a COM-POL-002; descuento efectivo y aprobación especial.',
        'quiebre':'Cobertura = existencia ÷ salidas de 30 días contra el mínimo de su clase (A 10, B 7, C 5 días); crítico con '
                  'menos de 5 días y pedidos pendientes; orden vencida sin llegar (OPE-POL-007). El peligro se proyecta con '
                  'LightGBM contra la próxima llegada; JEV valida el peligro y evalúa cada opción de reposición.',
        'bajo_costo':'Cada línea facturada con valor neto menor que cantidad por costo unitario avisa en Bandeja '
                     'y en vivo al evaluar las ventas. Informe inmediato con pérdida, posible causa y margen bruto '
                     'del vendedor de 30 días; el modelo configurado puede redactarlo en segundo plano. COM-POL-002 exige aprobación '
                     'escrita de Gerencia General. Gravedad orientativa: media desde 1% y alta desde 5% del margen, '
                     'o alta cuando no hay margen positivo; estos umbrales no vienen de la política.',
        'margen':'Alza de costo >5% sin ajuste de lista en 10 días hábiles (OPE-POL-007; salto a Bandeja, acumulado a Digest); '
                 'precio bajo la lista sin descuento registrado; caída >3 puntos del margen de 7 días frente a 8 semanas '
                 '(metricas.yaml) atribuida con el puente contable.'},
        autoridades={'gerencia':'CFO: aprueba planes dentro de política; no concede excepciones implícitas.',
            'gerencia_comercial':'Excepciones de descuento dentro del máximo especial de COM-POL-002.',
            'direccion_financiera':'Excepción expresa por exceso de cupo; no levanta bloqueos por mora.',
            'gerencia_general':'Venta bajo costo requiere atribución específica de Gerencia General.'},
        limitaciones=['Aprobar genera tareas y borradores; Centinela no modifica precios, órdenes ni pedidos.',
            'El inicio de sesión corporativo no está integrado: la identidad se declara por rol.',
            'No se alteran umbrales en el perfil oficial.', 'Cupo y atributos del catálogo son la foto actual.'])


@router.post('/chat',response_class=EventSourceResponse,
    responses={200: {'model': RespuestaChat, 'description': 'SSE: estado, respuesta (payload RespuestaChat), error y fin.'}})
def chat(solicitud:SolicitudChat):
    from plataforma import app as api
    with api.almacen.transaccion():
        corte=api.almacen.fecha_simulada
        contexto=api._alerta_o_404(solicitud.alert_id) if solicitud.alert_id else None
        cid=contexto.entidad.entidad_id if contexto and contexto.entidad.tipo_entidad=='cliente' else None
    if api.fuente is None:
        raise HTTPException(503,('sin_fuente','Configure una fuente para consultar datos'))
    ctx=Contexto(corte=corte,snapshot=api.fuente,alertas=api.listar_alertas,control=_control,alerta=contexto)
    def eventos():
        yield ServerSentEvent(event='estado',data={'mensaje':'Consultando evidencia de solo lectura'})
        try:
            respuesta,motivo=None,'El asistente con IA no está configurado; respondo con la consulta más cercana del catálogo.'
            if modelo := cliente_modelo(api.almacen.registrar_uso_ia):
                pasos=responder(solicitud.pregunta,solicitud.historial,ctx,
                                modelo)
                try:
                    while True:
                        yield ServerSentEvent(event='estado',data={'mensaje':next(pasos)})
                except StopIteration as fin:
                    respuesta=fin.value
                except FalloAgente as fallo:
                    log.warning('Asistente no disponible (%s): %s',fallo.codigo,fallo.mensaje)
                    motivo='El asistente con IA no está disponible en este momento; respondo con la consulta más cercana del catálogo.'
            if respuesta is None:
                respuesta=responder_basico(solicitud.pregunta,cid,ctx,motivo)
            registro={'query_ids':[q.query_id for q in respuesta.consultas],'politicas':[p.id for p in respuesta.politicas],
                      'herramientas':respuesta.herramientas,'modo':respuesta.modo,'categoria':respuesta.categoria}
            try:
                with api.almacen.transaccion():
                    if api.almacen.fecha_simulada!=corte:
                        raise ValueError('La fecha de corte cambió; repita la consulta')
                    for q in respuesta.consultas:api.almacen.consultas[q.query_id]=q
                    api.almacen.registrar('chat_consultado',solicitud.alert_id,registro)
            except psycopg.Error:
                log.warning('No se pudo registrar la consulta del chat en la bitácora: %s',registro,exc_info=True)
            yield ServerSentEvent(event='respuesta',data=respuesta.model_dump(mode='json'))
        except (ValueError,FalloAgente) as exc:
            yield ServerSentEvent(event='error',data={'mensaje':str(exc)})
        except Exception:
            log.exception('Chat no disponible')
            yield ServerSentEvent(event='error',data={'mensaje':'No se pudo consultar la fuente. Revise su disponibilidad.'})
        yield ServerSentEvent(event='fin',data={})
    return eventos()


def _control(area):
    """Mismo control que su pantalla; un error de disponibilidad vuelve al asistente como dato, no como fallo."""
    import psycopg
    from plataforma import app as api
    funcion={'cartera':api.control_cartera,'margen':api.control_margen,'descuentos':api.control_descuentos,
             'quiebre':api.riesgo_abastecimiento}[area]
    try:
        return funcion().model_dump(mode='json')
    except HTTPException as exc:
        raise ValueError(exc.detail[1] if isinstance(exc.detail,tuple) else str(exc.detail)) from exc
    except psycopg.Error as exc:
        raise ValueError('No se pudo consultar la base de datos para este control') from exc
