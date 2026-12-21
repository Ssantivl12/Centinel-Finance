"""API pública de Centinela (plan, sección 6.3). Opera al último día con datos de la fuente; sin fuente, datos de ejemplo."""

from plataforma.entorno import cargar_entorno

cargar_entorno()

import asyncio
import logging
import os
import threading
import uuid
from contextlib import asynccontextmanager
from functools import wraps
from datetime import datetime, timedelta, timezone
from collections.abc import AsyncIterable
from datetime import date

import psycopg
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent

from agentes.ejecutor import AccionNoPermitida, validar as validar_accion
from agentes.orquestador import crear_orquestador
from contratos.alerta import Alerta, Bandeja, EstadoAlerta, Severidad, TipoAlerta
from contratos.descuentos import ControlSemanal
from contratos.margen import ControlMargen
from contratos.inventario import ControlAbastecimiento
from contratos.cartera import ControlCartera
from contratos.api import Bitacora, DetalleAlerta, Expediente, FrenteExpediente, Error, EstadoSimulacion, ListaAlertas, ResultadoAvance
from contratos.paquete import DecisionHumana
from contratos.oferta import SolicitudOferta
from contratos.ejecucion import ArtefactoSandbox
from contratos.pricing import ResultadoPricing, SolicitudPricing
from contratos.seguimiento import (SeguimientoEntrada, Seguimiento, Seguimientos, CierreEpisodio, ActualizacionTarea,
                                   RevisionNotificacion)
from plataforma.trabajos import procesar_uno
from datos.clientes import fuente_configurada
from vigia.clientes import barrer
from vigia import descuentos as vigia_descuentos
from vigia import margen as vigia_margen
from vigia import quiebre as vigia_quiebre
from vigia import bajo_costo as vigia_bajo_costo
from plataforma.almacen import FECHA_FIN, FECHA_INICIO, Almacen, TransicionInvalida
from plataforma.cartera_simulada import SimulacionCartera, crear_router as crear_router_cartera_simulada
from plataforma.churn_simulado import crear_router as crear_router_churn_simulado
from plataforma.cotizaciones import crear_router as crear_router_cotizaciones
from vigia import DatosNoDisponibles, crear_monitor, crear_vigia
from vigia.cartera import TIPOS_CARTERA
from agentes.errores import FalloAgente
from agentes.modelos import proveedor_configurado
from plataforma.inventario import router as inventario_router
from plataforma.politicas import router as politicas_router
from plataforma.quiebre_simulado import crear_router as crear_router_quiebre_simulado
from plataforma.retencion_simulada import crear_router as crear_router_retencion_simulada
from plataforma.soporte import router as soporte_router

@asynccontextmanager
async def ciclo_vida(app):
    tareas = BackgroundTasks()
    try:
        with almacen.transaccion():
            if fuente is not None and almacen.fecha_simulada < FECHA_FIN:
                _actualizar_corte(tareas)
    except Exception:
        logging.getLogger(__name__).exception('No se pudo llevar el estado al último día con datos al iniciar')
    analisis = asyncio.create_task(tareas()) if tareas.tasks else None
    detener = threading.Event()
    def worker():
        while not detener.is_set():
            try:
                if not procesar_uno(almacen, orquestador): detener.wait(1)
            except Exception:
                import logging
                logging.getLogger(__name__).exception('Worker no disponible')
                detener.wait(5)
    hilo = threading.Thread(target=worker, daemon=True, name='centinela-trabajos') if almacen.persistente else None
    if hilo: hilo.start()
    yield
    detener.set()
    if analisis: analisis.cancel()
    if hilo: hilo.join(timeout=5)


app = FastAPI(title="Centinela API", version="0.3.0", lifespan=ciclo_vida)
app.include_router(inventario_router)
app.include_router(politicas_router)
app.include_router(soporte_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)
fuente = fuente_configurada()
almacen = Almacen(os.getenv('APP_DATABASE_URL'), ejemplos=fuente is None)
app.include_router(crear_router_cotizaciones(almacen))
app.include_router(crear_router_churn_simulado(almacen))
app.include_router(crear_router_cartera_simulada(almacen))
app.include_router(crear_router_quiebre_simulado(almacen))
app.include_router(crear_router_retencion_simulada(almacen))
orquestador = crear_orquestador(almacen)
vigia = crear_vigia()
monitor = crear_monitor()

def atomico(funcion):
    @wraps(funcion)
    def envuelta(*args, **kwargs):
        with almacen.transaccion():
            return funcion(*args, **kwargs)
    return envuelta


def con_datos(funcion):
    """Lee el snapshot del corte antes de tomar el candado. Con una base remota tarda segundos, y dentro de la
    transacción haría esperar a todas las demás peticiones, incluido el registro de consumo del asistente."""
    @wraps(funcion)
    def envuelta(*args, **kwargs):
        if fuente is not None:
            fuente(almacen.fecha_simulada)
        return funcion(*args, **kwargs)
    return envuelta


def _corte_vigente() -> date:
    with almacen.transaccion():
        return almacen.fecha_simulada


def programar(tipo, alert_id, tareas, decision=None):
    if almacen.persistente:
        almacen.encolar(tipo, alert_id, decision.model_dump(mode='json') if decision else None)
    elif tipo == 'analizar': tareas.add_task(orquestador.analizar, alert_id)
    else: tareas.add_task(orquestador.reanudar, alert_id, decision)


RESPUESTAS_ERROR = {codigo: {"model": Error} for codigo in (404, 409, 422, 503)}


def _error(status: int, codigo: str, mensaje: str, detalle=None) -> JSONResponse:
    return JSONResponse(status_code=status, content=Error(codigo=codigo, mensaje=mensaje, detalle=detalle).model_dump())


@app.exception_handler(HTTPException)
async def _http_error(_: Request, exc: HTTPException) -> JSONResponse:
    codigo, mensaje = exc.detail if isinstance(exc.detail, tuple) else ("error", str(exc.detail))
    return _error(exc.status_code, codigo, mensaje)


@app.exception_handler(RequestValidationError)
async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    detalle = [{"campo": ".".join(map(str, e["loc"])), "mensaje": e["msg"]} for e in exc.errors()]
    return _error(422, "validacion", "La solicitud no cumple el contrato", detalle)


@app.exception_handler(psycopg.Error)
async def _base_no_disponible(_: Request, exc: psycopg.Error) -> JSONResponse:
    """Fuente o persistencia en PostgreSQL: 503 con causa, no un 500 mudo. Los endpoints @atomico ya revirtieron."""
    logging.getLogger(__name__).exception("Error de PostgreSQL al atender la solicitud")
    mensaje = f"No se pudo consultar la base de datos ({exc.__class__.__name__})"
    if isinstance(exc, (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedObject, psycopg.errors.UndefinedColumn)):
        mensaje += ". Falta un objeto del esquema: aplique las migraciones con docker compose run --rm migraciones"
    return _error(503, "datos_no_disponibles", mensaje)


def _alerta_o_404(alert_id: str) -> Alerta:
    if alert_id not in almacen.alertas:
        raise HTTPException(404, ("no_encontrada", f"No existe la alerta {alert_id}"))
    return almacen.alertas[alert_id]


def _estado_simulacion() -> EstadoSimulacion:
    return EstadoSimulacion(fecha_simulada=almacen.fecha_simulada, fecha_inicio=FECHA_INICIO, fecha_fin=FECHA_FIN)


@app.get("/simulacion", response_model=EstadoSimulacion)
@atomico
def estado_simulacion() -> EstadoSimulacion:
    return _estado_simulacion()


@app.post('/pricing/simular',response_model=ResultadoPricing,responses=RESPUESTAS_ERROR)
@atomico
def simular_pricing(solicitud: SolicitudPricing):
    from pricing.datos import DatosInsuficientes, VERSION
    from pricing.servicio import simular_configurado
    from datos.clientes import evidencia
    if solicitud.fecha_corte != almacen.fecha_simulada:
        raise HTTPException(409,('corte_inconsistente','Use la fecha de corte vigente'))
    try:
        resultado = simular_configurado(solicitud)
    except FileNotFoundError as exc:
        raise HTTPException(503,('pricing_no_preparado','Falta el modelo entrenado o la fuente local; revise la configuración de pricing')) from exc
    except DatosInsuficientes as exc:
        raise HTTPException(422,('pricing_sin_evidencia',str(exc))) from exc
    q = evidencia('pricing_simulacion',solicitud.fecha_corte,[resultado.model_dump(mode='json')],
                  {'formula_version':VERSION,**solicitud.model_dump(mode='json')})
    almacen.consultas[q.query_id] = q
    resultado.consulta_id = q.query_id
    almacen.registrar('pricing_simulado',None,{'sku':resultado.sku,'estado':resultado.estado,
        'query_id':q.query_id,'modelo_id':resultado.modelo_id,'nuevo_costo':resultado.nuevo_costo})
    return resultado


def _despachar(nuevas, tareas):
    """Las alertas de Bandeja con agentes pasan a análisis; las notificaciones de venta bajo costo del día reciben
    su informe redactado por Claude en segundo plano (la plantilla ya está guardada)."""
    for ident in nuevas:
        alerta = almacen.alertas[ident]
        if orquestador and alerta.bandeja == 'bandeja' and orquestador.soporta(alerta):
            almacen.cambiar_estado(ident, EstadoAlerta.en_analisis, 'vigia')
            programar('analizar', ident, tareas)
    _despachar_informes(tareas)


def _despachar_informes(tareas):
    if not proveedor_configurado():
        return
    for alerta in almacen.alertas.values():
        if (alerta.tipo == 'venta_bajo_costo' and alerta.informe and alerta.informe.generado_por == 'plantilla'
                and not alerta.informe.redaccion_intentada and alerta.estado_episodio != 'cerrado'):
            almacen.encolar('informar', alerta.alert_id, {'version': alerta.informe.generado_en.isoformat()})
            if not almacen.persistente:
                tareas.add_task(procesar_uno, almacen, orquestador)


def _barrer_todo(snapshot):
    nuevas = [*barrer(almacen, snapshot), *vigia_descuentos.barrer(almacen, snapshot),
              *vigia_margen.barrer(almacen, snapshot), *vigia_quiebre.barrer(almacen, snapshot),
              *vigia_bajo_costo.barrer(almacen, snapshot)]
    from vigia.clientes import relacionar
    for alerta in almacen.alertas.values():
        if alerta.tipo == 'cliente_en_fuga' and alerta.entidad.entidad_id in snapshot.clientes:
            alerta.relacionadas = relacionar(alerta, almacen.alertas.values(), snapshot)
    return nuevas


@app.get('/descuentos/control', response_model=ControlSemanal, responses=RESPUESTAS_ERROR)
def control_descuentos(semana_fin: date | None = None) -> ControlSemanal:
    """Pasa o no pasa de cada vendedor en una semana cerrada al día simulado (por defecto, la última)."""
    from datos.descuentos import control_semanal, semana_cerrada
    if fuente is None:
        raise HTTPException(503, ('sin_fuente', 'Configure DATABASE_URL o CENTINELA_DATOS=csv y KIT_DIR'))
    corte = _corte_vigente()
    inicio, fin = semana_cerrada(semana_fin or corte)
    if fin > corte:
        raise HTTPException(409, ('semana_abierta', 'La semana todavía no termina en la fecha de corte'))
    control = control_semanal(fuente(corte), fin)
    if control is None:
        raise HTTPException(422, ('politica_no_vigente', f'COM-POL-002 no estaba vigente la semana del {inicio}'))
    with almacen.transaccion():
        vendedores = [{**v, 'alert_id': ident if (ident := vigia_descuentos.id_alerta(v['vendedor_id'], inicio))
                       in almacen.alertas else None} for v in control['vendedores']]
    no_pasan = sum(v['resultado'] == 'NO PASA' for v in vendedores)
    return ControlSemanal(**{**control, 'vendedores': vendedores}, pasan=len(vendedores)-no_pasan, no_pasan=no_pasan)


@app.get('/margen/control', response_model=ControlMargen, responses=RESPUESTAS_ERROR)
def control_margen() -> ControlMargen:
    """Margen por línea, revisiones de precio de OPE-POL-007 y precios fuera de lista al día simulado."""
    from datos.margen import control_margen as calcular
    if fuente is None:
        raise HTTPException(503, ('sin_fuente', 'Configure DATABASE_URL o CENTINELA_DATOS=csv y KIT_DIR'))
    corte = _corte_vigente()
    control = calcular(fuente(corte))
    if control is None:
        raise HTTPException(422, ('politica_no_vigente', f'OPE-POL-007 no estaba vigente el {corte}'))
    with almacen.transaccion():
        return _enlazar_margen(control)


def _enlazar_margen(control) -> ControlMargen:
    def existente(episodio):
        ident = vigia_margen.id_alerta(vigia_margen.tipo_de(episodio), episodio)
        return ident if ident in almacen.alertas else None

    lineas = []
    for l in control['lineas']:
        propia = next((a.alert_id for a in almacen.alertas.values() if a.tipo == 'margen_erosion'
                       and a.estado_episodio == 'activo' and (a.episodio or '').startswith(f"margen:linea:{l['linea']}:")), None)
        causa = l['explicada_por_episodio']
        lineas.append({**l, 'alert_id': propia,
                       'explicada_por': (existente(causa) if causa and causa.startswith('margen:') else causa),
                       'causas_explicacion': [{**c, 'alert_id': existente(c['episodio']) if c['episodio'].startswith('margen:') else None}
                                              for c in l['causas_explicacion']]})
    from datos.margen import episodio_alza, episodio_precio
    revisiones = [{**e, 'skus': e['filas'], 'alert_id': existente(episodio_alza(e['proveedor_id'], e['fecha_alza']))}
                  for e in control['revisiones']]
    precios = [{**p, 'alert_id': existente(episodio_precio(p['sku'], p['precio_unitario_cop']))}
               for p in control['precios_fuera_lista']]
    return ControlMargen(**{**control, 'lineas': lineas, 'revisiones': revisiones, 'precios_fuera_lista': precios})


@app.get('/cartera/control', response_model=ControlCartera, responses=RESPUESTAS_ERROR)
def control_cartera() -> ControlCartera:
    """Antigüedad, cupo, concentración y tendencia de pago al día simulado, con los expedientes de cada cliente."""
    from agentes.consultas import conectar
    from vigia.cartera import TIPOS_CARTERA, control_cartera as calcular
    url = os.environ.get('DATABASE_URL')
    if not url:
        raise HTTPException(503, ('sin_base', 'El control de cartera usa el Vigía SQL: configure DATABASE_URL'))
    alertas: dict[str, list[str]] = {}
    with almacen.transaccion():
        corte = almacen.fecha_simulada
        for a in sorted(almacen.alertas.values(), key=lambda a: a.alert_id):
            if a.tipo in TIPOS_CARTERA:
                alertas.setdefault(a.entidad.entidad_id, []).append(a.alert_id)
    with conectar(url) as conexion:
        return calcular(conexion, corte, alertas)


@app.get('/inventario/riesgo', response_model=ControlAbastecimiento, responses=RESPUESTAS_ERROR)
def riesgo_abastecimiento() -> ControlAbastecimiento:
    """SKU y bodegas bajo la cobertura mínima o con órdenes vencidas al día simulado, con su proyección."""
    from datos.quiebre import control_abastecimiento
    if fuente is None:
        raise HTTPException(503, ('sin_fuente', 'Configure DATABASE_URL o CENTINELA_DATOS=csv y KIT_DIR'))
    corte = _corte_vigente()
    datos_inv, modelo_inv = vigia_quiebre.cargar_inventario(corte)
    if datos_inv is None:
        raise HTTPException(503, ('inventario_no_configurado', 'Configure INVENTARIO_KIT_DIR o KIT_DIR con los CSV del kit'))
    control = control_abastecimiento(fuente(corte), datos_inv, modelo_inv)
    if control is None:
        raise HTTPException(422, ('politica_no_vigente', f'OPE-POL-007 no estaba vigente el {corte}'))
    with almacen.transaccion():
        activas = {a.entidad.entidad_id: a for a in almacen.alertas.values()
                   if a.tipo == 'quiebre_stock' and a.estado_episodio == 'activo'}
    filas = []
    for f in control['filas']:
        alerta = activas.get(f"{f['sku']}:{f['bodega_id']}")
        filas.append({**f, 'alert_id': alerta.alert_id if alerta else None, 'bandeja': str(alerta.bandeja) if alerta else None})
    return ControlAbastecimiento(**{**control, 'filas': filas})


@app.post("/simulacion/avanzar", response_model=ResultadoAvance, responses=RESPUESTAS_ERROR)
@atomico
def avanzar(tareas: BackgroundTasks, dias: int = Query(1, ge=1, le=31)) -> ResultadoAvance:
    """Detecta, verifica el resultado de las alertas ejecutadas y analiza solas las alertas nuevas de Bandeja.
    El Vigía SQL de cartera detecta una vez, en el día final; los barridos de snapshot corren por cada día.
    Sin DATABASE_URL el Vigía de cartera no detecta ni verifica."""
    inicio = almacen.fecha_simulada
    try:
        fecha, creadas = almacen.avanzar(dias, vigia, monitor)
    except DatosNoDisponibles as exc:
        raise HTTPException(503, ("datos_no_disponibles", str(exc))) from exc
    nuevas = [a.alert_id for a in creadas]
    SimulacionCartera(almacen).avanzar(inicio, fecha)
    if fuente:
        for dia in range(1, (fecha - inicio).days + 1):
            nuevas.extend(_barrer_todo(fuente(inicio + timedelta(days=dia))))
    _despachar(nuevas, tareas)
    return ResultadoAvance(fecha_simulada=fecha, alertas_creadas=nuevas)


def _releer_fuente():
    """Las revisiones explícitas leen la fuente de nuevo, sin la caché de las pantallas."""
    if refrescar := getattr(fuente, 'refrescar', None):
        refrescar()


def _actualizar_corte(tareas) -> ResultadoAvance:
    """La operación trabaja al último día con datos. Un estado anterior (una instalación nueva empieza en FECHA_INICIO)
    se lleva a ese día con una sola detección; ya en él, se repite la detección para recoger datos nuevos del día.
    Incluye el Vigía SQL de cartera, que /simulacion/evaluar no ejecuta. Las causas ya alertadas no se duplican."""
    _releer_fuente()
    try:
        if almacen.fecha_simulada < FECHA_FIN:
            _, creadas = almacen.avanzar((FECHA_FIN - almacen.fecha_simulada).days, vigia, monitor)
        else:
            creadas = almacen.detectar(vigia)
    except DatosNoDisponibles as exc:
        raise HTTPException(503, ("datos_no_disponibles", str(exc))) from exc
    nuevas = [a.alert_id for a in creadas] + _barrer_todo(fuente(almacen.fecha_simulada))
    fallidas = [a.alert_id for a in almacen.alertas.values() if a.estado == EstadoAlerta.error
                and a.estado_episodio in ('activo', 'en_observacion') and a.alert_id not in nuevas]
    _despachar(nuevas + fallidas, tareas)
    return ResultadoAvance(fecha_simulada=almacen.fecha_simulada, alertas_creadas=nuevas)


@app.post('/corte/actualizar', response_model=ResultadoAvance, responses=RESPUESTAS_ERROR)
@atomico
def actualizar_corte(tareas: BackgroundTasks) -> ResultadoAvance:
    """Revisa la fuente al último día con datos: detecta, verifica resultados vencidos y analiza las alertas nuevas."""
    if fuente is None:
        raise HTTPException(503, ('sin_fuente', 'Configure DATABASE_URL o CENTINELA_DATOS=csv y KIT_DIR'))
    return _actualizar_corte(tareas)


@app.post('/simulacion/evaluar', response_model=ResultadoAvance)
@atomico
def evaluar_corte(tareas: BackgroundTasks):
    if fuente is None:
        raise HTTPException(503, ('sin_fuente', 'Configure DATABASE_URL o CENTINELA_DATOS=csv y KIT_DIR'))
    _releer_fuente()
    nuevas = _barrer_todo(fuente(almacen.fecha_simulada))
    _despachar(nuevas, tareas)
    return ResultadoAvance(fecha_simulada=almacen.fecha_simulada, alertas_creadas=nuevas)


@app.post('/ventas/evaluar', response_model=ResultadoAvance, responses=RESPUESTAS_ERROR)
@atomico
def evaluar_ventas(tareas: BackgroundTasks):
    """Invocar tras facturar en la fuente: evalúa pérdidas al reloj actual sin esperar al barrido general ni a Claude."""
    if fuente is None:
        raise HTTPException(503, ('sin_fuente', 'Configure DATABASE_URL o CENTINELA_DATOS=csv y KIT_DIR'))
    _releer_fuente()
    nuevas = vigia_bajo_costo.barrer(almacen, fuente(almacen.fecha_simulada))
    _despachar_informes(tareas)
    return ResultadoAvance(fecha_simulada=almacen.fecha_simulada, alertas_creadas=nuevas)


@app.post("/simulacion/reiniciar", response_model=EstadoSimulacion, responses=RESPUESTAS_ERROR)
@atomico
def reiniciar(dia: date | None = None) -> EstadoSimulacion:
    if dia and not FECHA_INICIO <= dia <= FECHA_FIN:
        raise HTTPException(422, ("fuera_de_rango", f"El día debe estar entre {FECHA_INICIO} y {FECHA_FIN}"))
    try:
        almacen.reiniciar(dia)
    except TransicionInvalida as exc:
        raise HTTPException(409, ('trabajo_activo', str(exc))) from exc
    return _estado_simulacion()


@app.get("/alertas", response_model=ListaAlertas)
@atomico
def listar_alertas(
    estado: EstadoAlerta | None = None,
    bandeja: Bandeja | None = None,
    tipo: TipoAlerta | None = None,
    severidad: Severidad | None = None,
) -> ListaAlertas:
    filtros = {"estado": estado, "bandeja": bandeja, "tipo": tipo, "severidad": severidad}
    alertas = [
        a for a in almacen.alertas.values()
        if all(valor is None or getattr(a, campo) == valor for campo, valor in filtros.items())
    ]
    alertas.sort(key=lambda a: a.impacto.monto_cop or 0, reverse=True)
    exposiciones = {}
    for a in alertas:
        if (a.estado_episodio in ('activo','en_observacion') and not a.cerrada_por_recompra
                and a.impacto.tipo_impacto != 'perdida_realizada'):
            clave = a.impacto.exposicion_id or a.alert_id
            exposiciones[clave] = max(exposiciones.get(clave, 0), a.impacto.monto_cop or 0)
    return ListaAlertas(total_en_riesgo_cop=sum(exposiciones.values()), alertas=alertas)


@app.get("/alertas/{alert_id}", response_model=DetalleAlerta, responses=RESPUESTAS_ERROR)
@atomico
def detalle_alerta(alert_id: str) -> DetalleAlerta:
    alerta = _alerta_o_404(alert_id)
    paquete = almacen.paquetes.get(alert_id)
    ids = set(alerta.evidence_refs) | set(alerta.impacto.query_ids) | {m.query_id for m in alerta.metricas} | set(alerta.cierre_query_ids)
    ids |= {q for e in almacen.bitacora if e.alert_id == alert_id and e.tipo == 'chat_consultado'
            for q in e.datos.get('query_ids', [])}
    if paquete:
        ids |= {a.query_id for a in paquete.afirmaciones} | set(paquete.causa.query_ids)
        ids |= {q for alt in paquete.alternativas for q in alt.impacto_esperado.query_ids}
    verificaciones = almacen.verificaciones.get(alert_id, [])
    ids |= {m.query_id for v in verificaciones for m in v.metricas}
    consultas = [almacen.consultas[q] for q in sorted(ids) if q in almacen.consultas]
    ejecuciones=[v for v in almacen.sandbox.values() if v.get('alert_id')==alert_id or v['clave'].startswith(alert_id+':')]
    return DetalleAlerta(alerta=alerta, paquete=paquete, consultas=consultas, verificaciones=verificaciones,
                         ejecuciones=ejecuciones)


@app.get("/alertas/{alert_id}/expediente", responses=RESPUESTAS_ERROR)
@atomico
def expediente(alert_id: str) -> Expediente:
    """Vista de lectura de vínculos directos. Cada área conserva su autoridad y sus importes."""
    origen = _alerta_o_404(alert_id)
    relacionados = sorted(a.alert_id for a in almacen.alertas.values()
                          if a.alert_id != alert_id and a.fecha_simulada <= almacen.fecha_simulada
                          and (a.alert_id in origen.relacionadas or alert_id in a.relacionadas))
    ids = [alert_id, *relacionados]
    frentes = []
    for ident in ids:
        detalle = detalle_alerta(ident)
        pasos = []
        for ejecucion in detalle.ejecuciones:
            hechos = {p.paso_id for p in ejecucion.artefactos if p.estado == "realizada"}
            pasos.extend(p.paso_id for p in ejecucion.artefactos
                         if p.paso_id and p.estado != "realizada" and set(p.depende_de) <= hechos)
        frentes.append(FrenteExpediente(detalle=detalle, pasos_disponibles=pasos,
                                       seguimientos=almacen.seguimientos.get(ident, [])))
    inicio = next((i+1 for i in range(len(almacen.bitacora)-1, -1, -1)
                   if almacen.bitacora[i].tipo == "simulacion_reiniciada"), 0)
    eventos = [e for e in almacen.bitacora[inicio:] if e.alert_id in ids]
    return Expediente(origen=alert_id, corte=almacen.fecha_simulada, frentes=frentes,
                      bitacora=Bitacora(integra=almacen.bitacora_integra(), eventos=eventos))


@app.post("/alertas/{alert_id}/analizar", status_code=202, response_model=Alerta, responses=RESPUESTAS_ERROR)
@con_datos
@atomico
def analizar(alert_id: str, tareas: BackgroundTasks) -> Alerta:
    alerta = _alerta_o_404(alert_id)
    if orquestador is None:
        raise HTTPException(503, ("sin_credenciales", "Configure el proveedor de IA y una fuente de datos"))
    if not orquestador.soporta(alerta):
        raise HTTPException(409, ("tipo_no_soportado", f"Todavía no hay agentes para alertas de tipo {alerta.tipo}"))
    if alerta.estado not in (EstadoAlerta.nueva, EstadoAlerta.error, EstadoAlerta.propuesta, EstadoAlerta.evidencia_insuficiente):
        raise HTTPException(409, ("transicion_invalida", f"No se puede analizar una alerta en estado {alerta.estado}"))
    if alerta.estado_episodio not in ('activo','en_observacion'):
        raise HTTPException(409, ('episodio_cerrado', 'El episodio está cerrado'))
    if vigia and alerta.tipo in TIPOS_CARTERA:
        try:
            actual = next((d for d in vigia(almacen.fecha_simulada)
                           if (d.tipo, d.clave_causa) == (alerta.tipo, alerta.clave_causa)), None)
        except DatosNoDisponibles as exc:
            raise HTTPException(503, ("datos_no_disponibles", str(exc))) from exc
        if actual is None:
            raise HTTPException(409, ("sin_evidencia", "Ya no se observa la causa financiera al corte"))
        nueva = actual.armar(alert_id)
        for campo in ("titulo", "metricas", "impacto", "evidence_refs", "confianza", "severidad", "fecha_simulada"):
            setattr(alerta, campo, getattr(nueva, campo))
        for q in actual.consultas:
            almacen.consultas[q.query_id] = q
    elif alerta.data_version and fuente:
        snapshot = fuente(almacen.fecha_simulada)
        if alerta.cerrada_por_recompra:
            raise HTTPException(409, ('episodio_cerrado', 'El cliente ya recompró'))
        alerta.fecha_simulada = almacen.fecha_simulada
        alerta.data_version = snapshot.version
        if alerta.tipo == 'cliente_en_fuga':
            from vigia.clientes import CONSULTAS_CHURN, detectar as detectar_churn
            actual=next((a for a in detectar_churn(snapshot) if a.entidad.entidad_id==alerta.entidad.entidad_id),None)
            if actual:
                for campo in ('titulo','metricas','impacto','evidence_refs','confianza','detector'):
                    setattr(alerta,campo,getattr(actual,campo))
            qs=[snapshot.consulta(n,alerta.entidad.entidad_id) for n in CONSULTAS_CHURN]
            if actual is None:
                alerta.estado_episodio='en_observacion'
                alerta.titulo=f'{alerta.entidad.entidad_id}: revisar desaparición de las señales'
                alerta.metricas=[]
                alerta.impacto.monto_cop=None
            alerta.evidence_refs=[q.query_id for q in qs]
            for q in qs: almacen.consultas[q.query_id]=q
        elif alerta.tipo == 'descuento_fuera_politica':
            from datos.descuentos import control_semanal, evidencia_vendedor
            fin = vigia_descuentos.semana_de(alerta)
            control = control_semanal(snapshot, fin)
            fila = next((v for v in control['vendedores'] if v['vendedor_id'] == alerta.entidad.entidad_id), None) if control else None
            if fila is None:
                raise HTTPException(409, ('sin_evidencia', 'No hay control vigente para este vendedor'))
            qs = evidencia_vendedor(snapshot, alerta.entidad.entidad_id, fin)
            actual = vigia_descuentos._alerta(fila, control, qs, snapshot, datetime.now(timezone.utc))
            for campo in ('titulo', 'metricas', 'impacto', 'evidence_refs', 'confianza'):
                setattr(alerta, campo, getattr(actual, campo))
            if fila['resultado'] == 'PASA':
                alerta.estado_episodio = 'en_observacion'
                alerta.titulo = f'{alerta.entidad.entidad_id}: el control actualizado pasa; revisar el cierre'
            for q in qs: almacen.consultas[q.query_id] = q
        elif alerta.tipo == 'quiebre_stock':
            datos_inv, modelo_inv = vigia_quiebre.cargar_inventario(snapshot.corte)
            resultado = vigia_quiebre.construir(snapshot, datos_inv, modelo_inv, alerta.episodio) if datos_inv is not None else None
            if resultado is None:
                raise HTTPException(409, ('sin_evidencia', 'El SKU ya no está bajo el mínimo ni tiene órdenes vencidas'))
            actual, qs = resultado
            for campo in ('titulo', 'metricas', 'impacto', 'evidence_refs', 'confianza', 'severidad'):
                setattr(alerta, campo, getattr(actual, campo))
            for q in qs: almacen.consultas[q.query_id] = q
        elif alerta.tipo in ('margen_erosion', 'precio_fuera_lista'):
            resultado = vigia_margen.construir(snapshot, alerta.episodio)
            if resultado is None:
                raise HTTPException(409, ('sin_evidencia', 'La causa ya no tiene evidencia al corte actual'))
            actual, qs = resultado
            for campo in ('titulo', 'metricas', 'impacto', 'evidence_refs', 'confianza', 'severidad', 'estado_episodio'):
                setattr(alerta, campo, getattr(actual, campo))
            for q in qs: almacen.consultas[q.query_id] = q
    almacen.cambiar_estado(alert_id, EstadoAlerta.en_analisis, "orquestador")
    programar('analizar', alert_id, tareas)
    return alerta


@app.post("/alertas/{alert_id}/decision", response_model=Alerta, responses=RESPUESTAS_ERROR)
@atomico
def decidir(alert_id: str, decision: DecisionHumana, tareas: BackgroundTasks) -> Alerta:
    alerta = _alerta_o_404(alert_id)
    paquete = almacen.paquetes.get(alert_id)
    if decision.id_solicitud:
        anterior = next((d for d in almacen.decisiones if d["alert_id"] == alert_id
                         and d.get("id_solicitud") == decision.id_solicitud), None)
        if anterior:
            if any(anterior.get(k) != v for k, v in decision.model_dump(mode="json").items()):
                raise HTTPException(409, ("identidad_en_conflicto", "La solicitud ya corresponde a otra decisión"))
            return alerta
    if alerta.estado != EstadoAlerta.propuesta or paquete is None:
        raise HTTPException(409, ('transicion_invalida', 'Solo se decide sobre una propuesta disponible'))
    if alerta.estado_episodio not in ('activo', 'en_observacion'):
        raise HTTPException(409, ('episodio_cerrado', 'El episodio está cerrado'))
    if decision.version_paquete != paquete.version_paquete:
        raise HTTPException(409, ('version_obsoleta', 'Revise la versión vigente de la propuesta'))
    roles = {r for a in paquete.alternativas for r in a.roles_permitidos} or {'gerencia', 'cartera'}
    if decision.rol not in roles:
        raise HTTPException(409, ('accion_no_permitida', 'El rol no puede decidir este plan'))
    if decision.accion_id and paquete and decision.accion_id not in {a.accion_id for a in paquete.alternativas}:
        raise HTTPException(409, ("accion_no_permitida", f"La acción {decision.accion_id} no está entre las alternativas"))
    if decision.decision != 'rechazar':
        alternativa = next(a for a in paquete.alternativas if a.accion_id == decision.accion_id)
        try:
            validar_accion(alternativa, decision.parametros if decision.parametros is not None else alternativa.parametros)
            if alternativa.roles_permitidos and decision.rol not in alternativa.roles_permitidos:
                raise AccionNoPermitida('El rol no está habilitado para esta alternativa')
            if decision.decision == 'aprobar' and decision.parametros is not None and decision.parametros != alternativa.parametros:
                raise AccionNoPermitida('Guarde los cambios como una nueva versión antes de aprobar')
        except AccionNoPermitida as exc:
            raise HTTPException(409, ('accion_no_permitida', str(exc))) from exc
    reanudar = orquestador is not None and orquestador.en_pausa(alert_id)
    alerta = almacen.alertas[alert_id]
    if decision.decision != 'rechazar' and not reanudar:
        raise HTTPException(409, ('sin_pausa', 'El análisis debe terminar antes de decidir'))
    if reanudar:
        try:
            orquestador.validar_decision(alert_id, decision)
        except FalloAgente as exc:
            raise HTTPException(503, (exc.codigo, exc.mensaje)) from exc
        except AccionNoPermitida as exc:
            raise HTTPException(409, ("accion_no_permitida", str(exc))) from exc
    if decision.decision == 'editar':
        alternativa = next(a for a in paquete.alternativas if a.accion_id == decision.accion_id)
        anteriores = alternativa.parametros
        alternativa.parametros = decision.parametros
        paquete.version_paquete += 1
        almacen.registrar('propuesta_editada', alert_id, {'version_paquete': paquete.version_paquete,
            'accion_id': decision.accion_id, 'parametros': decision.parametros, 'usuario': decision.usuario,
            'impacto': 'no_cuantificado; nota/plazo no modifica condiciones comerciales'})
        almacen.decisiones.append({'alert_id': alert_id, 'fecha_simulada': str(almacen.fecha_simulada),
                                  'accion_recomendada': paquete.recomendacion.estratega_accion_id,
                                  'parametros_anteriores': anteriores, **decision.model_dump(mode='json')})
        return alerta
    try:
        alerta = almacen.decidir(alert_id, decision)
    except TransicionInvalida as exc:
        raise HTTPException(409, ("transicion_invalida", str(exc))) from exc
    if reanudar:
        programar('reanudar', alert_id, tareas, decision)
    return alerta


@app.get("/bitacora", response_model=Bitacora)
@atomico
def bitacora(alert_id: str | None = None) -> Bitacora:
    eventos = [e for e in almacen.bitacora if alert_id is None or e.alert_id == alert_id]
    return Bitacora(integra=almacen.bitacora_integra(), eventos=eventos)


@app.get("/eventos", response_class=EventSourceResponse)
async def eventos() -> AsyncIterable[ServerSentEvent]:
    cola = almacen.suscribir()
    try:
        yield ServerSentEvent(comment='conectado')
        while True:
            evento, datos = await cola.get()
            yield ServerSentEvent(event=evento, data=datos)
    finally:
        almacen.desuscribir(cola)


@app.post('/alertas/{alert_id}/seguimientos', response_model=Seguimiento, status_code=201)
@atomico
def registrar_seguimiento(alert_id: str, entrada: SeguimientoEntrada):
    alerta = _alerta_o_404(alert_id)
    if alerta.tipo != 'cliente_en_fuga':
        raise HTTPException(409, ('dominio_incorrecto', 'Este seguimiento pertenece al caso comercial'))
    if entrada.fecha > almacen.fecha_simulada or entrada.fecha < alerta.fecha_simulada:
        raise HTTPException(422, ('fecha_invalida', 'El seguimiento debe estar entre el corte de la alerta y la fecha de corte actual'))
    seguimiento = Seguimiento(**entrada.model_dump(), seguimiento_id=uuid.uuid4().hex,
                              alert_id=alert_id, registrado_en=datetime.now(timezone.utc))
    almacen.seguimientos.setdefault(alert_id, []).append(seguimiento)
    almacen.registrar('seguimiento_registrado', alert_id, seguimiento.model_dump(mode='json'))
    return seguimiento


@app.get('/alertas/{alert_id}/seguimientos', response_model=Seguimientos)
@atomico
def obtener_seguimiento(alert_id: str):
    _alerta_o_404(alert_id)
    return Seguimientos(registros=almacen.seguimientos.get(alert_id, []))


@app.post('/alertas/{alert_id}/revisada', response_model=Alerta, responses={**RESPUESTAS_ERROR, 403: {'model': Error}})
@atomico
def marcar_revisada(alert_id: str, entrada: RevisionNotificacion):
    """Acusa recibo de la versión consultada; no recupera la pérdida ni ejecuta medidas sobre el vendedor."""
    alerta = _alerta_o_404(alert_id)
    if alerta.tipo != 'venta_bajo_costo':
        raise HTTPException(409, ('dominio_incorrecto', 'Solo las notificaciones de venta bajo costo se marcan como revisadas'))
    if entrada.rol != 'gerencia':
        raise HTTPException(403, ('rol_no_permitido', 'La notificación es para la gerencia'))
    if alerta.informe is None or entrada.informe_generado_en != alerta.informe.generado_en:
        raise HTTPException(409, ('informe_actualizado', 'El informe cambió; revise la versión actual antes de marcarla como revisada'))
    if alerta.estado_episodio == 'cerrado':
        return alerta
    alerta.estado_episodio = 'cerrado'
    alerta.cierre_fecha = almacen.fecha_simulada
    alerta.cierre_motivo = entrada.nota or 'Revisada por la gerencia'
    alerta.cierre_query_ids = list(alerta.evidence_refs)
    almacen.registrar('notificacion_revisada', alert_id, entrada.model_dump(mode='json'))
    almacen.publicar('notificacion_revisada', {'alert_id': alert_id})
    return alerta


@app.post('/alertas/{alert_id}/cierre', response_model=Alerta)
@atomico
def cerrar_episodio(alert_id: str, entrada: CierreEpisodio):
    alerta=_alerta_o_404(alert_id)
    if alerta.tipo not in ('cliente_en_fuga','mora_creciente'):
        raise HTTPException(409,('dominio_incorrecto','El cierre requiere un episodio de cliente'))
    if alerta.estado in ('en_analisis','aprobada'):
        raise HTTPException(409,('trabajo_activo','Espere a que termine el trabajo antes de cerrar'))
    permitidos={'gerencia','comercial'} if alerta.tipo=='cliente_en_fuga' else {'gerencia','cartera'}
    if entrada.rol not in permitidos:
        raise HTTPException(403,('rol_no_permitido','El rol no corresponde al escenario'))
    for ident in entrada.query_ids:
        q=almacen.consultas.get(ident)
        if q is None or q.fecha_corte!=almacen.fecha_simulada or q.parametros.get('cliente_id')!=alerta.entidad.entidad_id:
            raise HTTPException(422,('evidencia_invalida','El cierre necesita evidencia actual del cliente'))
    if alerta.estado_episodio=='cerrado':
        return alerta
    alerta.estado_episodio='cerrado'; alerta.cierre_fecha=almacen.fecha_simulada
    alerta.cierre_motivo=entrada.motivo; alerta.cierre_query_ids=entrada.query_ids
    almacen.registrar('episodio_cerrado',alert_id,entrada.model_dump(mode='json'))
    return alerta


@app.post('/alertas/{alert_id}/tareas/{paso_id}', response_model=ArtefactoSandbox)
@atomico
def actualizar_tarea(alert_id: str, paso_id: str, entrada: ActualizacionTarea):
    alerta=_alerta_o_404(alert_id)
    if not alerta.fecha_simulada<=entrada.fecha<=almacen.fecha_simulada:
        raise HTTPException(422,('fecha_invalida','La fecha debe estar dentro del período observable'))
    artefactos=[p for v in almacen.sandbox.values() if v.get('alert_id')==alert_id
                for p in v['artefactos']]
    tarea=next((p for p in artefactos if p.get('paso_id')==paso_id),None)
    if tarea is None:
        raise HTTPException(404,('tarea_no_encontrada','No existe una tarea aprobada con ese identificador'))
    responsable=tarea['responsable'].lower()
    if entrada.rol!='gerencia' and entrada.rol not in responsable:
        raise HTTPException(403,('rol_no_permitido','Solo el responsable o el CFO puede registrar la tarea'))
    if tarea['estado']=='realizada':
        return tarea
    for dependencia in tarea.get('depende_de',[]):
        anterior=next((p for p in artefactos if p.get('paso_id')==dependencia),None)
        if not anterior or anterior['estado']!='realizada' or anterior.get('fecha_realizacion','')>str(entrada.fecha):
            raise HTTPException(409,('dependencia_pendiente','Complete los pasos previos en orden cronológico'))
    tarea.update(estado=entrada.estado,fecha_realizacion=str(entrada.fecha),resultado=entrada.nota,usuario=entrada.usuario)
    almacen.registrar('tarea_actualizada',alert_id,{'paso_id':paso_id,**entrada.model_dump(mode='json')})
    if entrada.estado=='realizada' and tarea['tipo']=='borrador_contacto':
        seguimiento=Seguimiento(fecha=entrada.fecha,tipo='contacto',nota=entrada.nota,usuario=entrada.usuario,
            seguimiento_id=uuid.uuid4().hex,alert_id=alert_id,registrado_en=datetime.now(timezone.utc))
        almacen.seguimientos.setdefault(alert_id,[]).append(seguimiento)
    return tarea


@app.post('/alertas/{alert_id}/oferta', response_model=DetalleAlerta)
@atomico
def preparar_oferta(alert_id: str, solicitud: SolicitudOferta):
    from agentes.ofertas import simular
    from contratos.paquete import PasoAccion
    alerta=_alerta_o_404(alert_id); paquete=almacen.paquetes.get(alert_id)
    if alerta.tipo!='cliente_en_fuga' or alerta.estado!='propuesta' or not paquete or fuente is None:
        raise HTTPException(409,('sin_propuesta','Se requiere una propuesta comercial con fuente disponible'))
    if solicitud.version_paquete!=paquete.version_paquete or paquete.fecha_corte!=almacen.fecha_simulada or alerta.estado_episodio not in ('activo','en_observacion'):
        raise HTTPException(409,('contexto_obsoleto','Actualice el análisis y la versión antes de simular'))
    alternativa=next((a for a in paquete.alternativas if a.accion_id==solicitud.accion_id),None)
    if not alternativa or not alternativa.pasos:
        raise HTTPException(422,('plan_invalido','Seleccione un plan comercial con pasos'))
    if orquestador is None or not orquestador.en_pausa(alert_id):
        raise HTTPException(409, ('sin_pausa', 'Complete el análisis antes de preparar una oferta'))
    _releer_fuente()
    snapshot=fuente(almacen.fecha_simulada)
    if snapshot.version!=paquete.data_version:
        raise HTTPException(409,('contexto_obsoleto','Los datos cambiaron; vuelva a analizar'))
    try:
        q, oferta=simular(snapshot,alerta.entidad.entidad_id,solicitud)
    except ValueError as exc:
        raise HTTPException(422,('oferta_no_permitida',str(exc))) from exc
    almacen.consultas[q.query_id]=q
    alternativa.pasos=[p for p in alternativa.pasos if p.tipo!='oferta_borrador']
    alternativa.pasos.append(PasoAccion(paso_id=f'{alternativa.accion_id}-oferta',tipo='oferta_borrador',
        descripcion='Revisar la oferta calculada antes de comunicarla; no garantiza recuperación.',
        responsable='Comercial',depende_de=[alternativa.pasos[-1].paso_id]))
    alternativa.parametros={**alternativa.parametros,'oferta':oferta}
    alternativa.impacto_esperado.query_ids=list(dict.fromkeys([*alternativa.impacto_esperado.query_ids,q.query_id]))
    alternativa.consecuencias={'margen':'Margen de la oferta calculado en el anexo; beneficio de retención desconocido.',
        'caja':'Contado' if solicitud.contado else 'Incrementa exposición de crédito si se formaliza.',
        'clientes':'Un incentivo puede subsidiar compras existentes; no se estima conversión.',
        'operacion':'Stock observado, sin reserva ni compromiso de entrega.'}
    paquete.version_paquete+=1
    almacen.registrar('oferta_simulada',alert_id,{'version_paquete':paquete.version_paquete,
        'solicitud':solicitud.model_dump(mode='json'),'query_id':q.query_id})
    return detalle_alerta(alert_id)
