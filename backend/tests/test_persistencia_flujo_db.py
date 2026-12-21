"""Reinicio real con PostgreSQL; crea y elimina su propia base desechable."""
import os
import uuid
from datetime import date
from pathlib import Path

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from langgraph.checkpoint.postgres import PostgresSaver

from agentes.orquestador import Orquestador
from contratos.paquete import DecisionHumana
from plataforma.almacen import Almacen
from plataforma.cartera_simulada import crear_router as crear_router_cartera_simulada
from plataforma.churn_simulado import crear_router as crear_router_churn_simulado
from plataforma.quiebre_simulado import crear_router as crear_router_quiebre_simulado
from plataforma.trabajos import procesar_uno
from tests.falsos import ClaudeFalso, guion_ok

ADMIN = os.getenv('TEST_APP_ADMIN_URL')
pytestmark = [pytest.mark.db, pytest.mark.skipif(not ADMIN, reason='Falta TEST_APP_ADMIN_URL para crear una base aislada')]


@pytest.fixture
def base_aislada():
    nombre = 'centinela_test_' + uuid.uuid4().hex
    with psycopg.connect(ADMIN, autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(nombre)))
        url = make_conninfo(ADMIN, dbname=nombre)
        try:
            with psycopg.connect(url, autocommit=True, row_factory=dict_row, prepare_threshold=0) as c:
                c.execute((Path(__file__).resolve().parents[2]/'infra/db/04_plataforma.sql').read_text(encoding='utf-8'), prepare=False)
                c.execute('SET search_path TO centinela_app')
                PostgresSaver(c).setup()
            yield url
        finally:
            admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(nombre)))


def evidencia(a):
    return lambda alerta, escenario: [a.consultas[q] for q in ('Q-0001','Q-0002','Q-0003')]


def test_reinicio_en_pausa_y_con_decision_pendiente_no_duplica(base_aislada):
    url=base_aislada
    almacen=Almacen(url)
    with almacen.transaccion():
        almacen.cambiar_estado('A-0001','en_analisis','prueba')
        trabajo=almacen.encolar('analizar','A-0001')
    class SinTransaccion(ClaudeFalso):
        def estructurado(self, **kw):
            assert not getattr(almacen._local,'activa',False), 'No conservar transacciones durante llamadas al modelo'
            return super().estructurado(**kw)
    with psycopg.connect(url,autocommit=True,row_factory=dict_row,prepare_threshold=0) as c:
        c.execute('SET search_path TO centinela_app')
        orq=Orquestador(SinTransaccion(guion_ok()),almacen,evidencia(almacen),checkpointer=PostgresSaver(c))
        assert procesar_uno(almacen,orq)
        assert orq.en_pausa('A-0001')
    almacen=Almacen(url)
    assert almacen.trabajos[trabajo]['estado']=='completado'
    with psycopg.connect(url,autocommit=True,row_factory=dict_row,prepare_threshold=0) as c:
        c.execute('SET search_path TO centinela_app')
        orq=Orquestador(ClaudeFalso({}),almacen,evidencia(almacen),checkpointer=PostgresSaver(c))
        assert orq.en_pausa('A-0001')
        decision=DecisionHumana(decision='aprobar',accion_id='pedidos_solo_contado',usuario='cfo.demo',rol='gerencia',version_paquete=1)
        with almacen.transaccion():
            orq.validar_decision('A-0001',decision)
            almacen.decidir('A-0001',decision)
            almacen.encolar('reanudar','A-0001',decision.model_dump(mode='json'))
    almacen=Almacen(url)
    with psycopg.connect(url,autocommit=True,row_factory=dict_row,prepare_threshold=0) as c:
        c.execute('SET search_path TO centinela_app')
        orq=Orquestador(ClaudeFalso({}),almacen,evidencia(almacen),checkpointer=PostgresSaver(c))
        assert procesar_uno(almacen,orq)
        assert not procesar_uno(almacen,orq)
    almacen=Almacen(url)
    assert almacen.alertas['A-0001'].estado=='ejecutada'
    assert len(almacen.sandbox)==1 and len(almacen.decisiones)==1
    assert almacen.bitacora_integra()
    with almacen.transaccion():
        next(iter(almacen.sandbox.values()))["artefactos"][0]["estado"] = "realizada"
        almacen.registrar("tarea_actualizada", "A-0001", {"estado": "realizada"})
    nuevo = Almacen(url)
    assert nuevo.bitacora_integra()
    assert next(e for e in nuevo.bitacora if e.tipo == "accion_ejecutada").datos["artefactos"][0]["estado"] == "borrador"
    with almacen.transaccion():
        almacen.reiniciar(None)
    nuevo=Almacen(url)
    assert nuevo.bitacora_integra() and any(e.tipo=='decision_humana' for e in nuevo.bitacora)
    with psycopg.connect(url) as c:
        assert c.execute('SELECT count(*) FROM centinela_app.simulaciones').fetchone()[0]==1


def test_lease_interrumpido_y_rollback_conservan_trabajo(base_aislada):
    almacen=Almacen(base_aislada)
    with almacen.transaccion():
        almacen.cambiar_estado('A-0001','en_analisis','prueba')
        ident=almacen.encolar('analizar','A-0001')
        almacen.trabajos[ident].update(estado='ejecutando',lease_hasta='2020-01-01T00:00:00+00:00',intentos=1)
    nuevo=Almacen(base_aislada)
    orq=Orquestador(ClaudeFalso(guion_ok()),nuevo,evidencia(nuevo))
    assert procesar_uno(nuevo,orq)
    assert nuevo.trabajos[ident]['intentos']==2 and nuevo.alertas['A-0001'].estado=='propuesta'
    with pytest.raises(RuntimeError), nuevo.transaccion():
        nuevo.registrar('no_debe_guardarse',None,{})
        raise RuntimeError('fallo antes de commit')
    assert not any(e.tipo=='no_debe_guardarse' for e in Almacen(base_aislada).bitacora)


def _version(url):
    with psycopg.connect(url) as c:
        return c.execute('SELECT actualizado_en FROM centinela_app.estado WHERE id=1').fetchone()[0]


def test_dos_procesos_comparten_estado_y_la_lectura_no_reescribe(base_aislada):
    a, b = Almacen(base_aislada), Almacen(base_aislada)
    version = _version(base_aislada)
    with a.transaccion():
        assert a.alertas['A-0001'].estado == 'nueva'
    assert _version(base_aislada) == version
    with b.transaccion():
        b.cambiar_estado('A-0001', 'en_analisis', 'otro_proceso')
    with a.transaccion():
        assert a.alertas['A-0001'].estado == 'en_analisis'
        a.registrar('desde_a', None, {})
    with b.transaccion():
        assert b.bitacora[-1].tipo == 'desde_a' and b.bitacora_integra()
    with psycopg.connect(base_aislada) as c:
        assert c.execute('SELECT count(*) FROM centinela_app.auditoria').fetchone()[0] == len(b.bitacora)


def test_auditoria_alterada_se_rechaza_y_no_cambia_el_estado(base_aislada):
    almacen = Almacen(base_aislada)
    with almacen.transaccion():
        almacen.registrar('original', None, {})
    with psycopg.connect(base_aislada) as c:
        c.execute("UPDATE centinela_app.auditoria SET huella='alterada' WHERE secuencia=1")
    with pytest.raises(ValueError, match='auditoría'), almacen.transaccion():
        almacen.registrar('posterior', None, {})
    assert [e.tipo for e in Almacen(base_aislada).bitacora] == ['original']


def test_se_reconecta_si_la_base_cierra_la_conexion(base_aislada):
    almacen = Almacen(base_aislada)
    pid = almacen._repositorio._conexion.info.backend_pid
    with psycopg.connect(base_aislada, autocommit=True) as c:
        c.execute('SELECT pg_terminate_backend(%s)', (pid,))
    with almacen.transaccion():
        almacen.registrar('tras_reconectar', None, {})
    assert almacen._repositorio._conexion.info.backend_pid != pid
    assert Almacen(base_aislada).bitacora[-1].tipo == 'tras_reconectar'


def test_reinicio_conserva_restriccion_y_cotizacion_aceptada(base_aislada):
    from contratos.cotizaciones import DatosCotizacion, RegistrarEtapa
    from plataforma.cotizaciones import SimulacionCotizaciones

    almacen = Almacen(base_aislada)
    simulacion = SimulacionCotizaciones(almacen)
    fechas = (date(2026, 2, 2), date(2026, 2, 9))
    for ident, fecha in zip(("C1", "C2"), fechas):
        with almacen.transaccion():
            almacen.fecha_simulada = fecha
            simulacion.aplicar(ident, RegistrarEtapa(
                accion="registrar_etapa", usuario="V01", rol="vendedor", etapa="aceptada", fecha_hecho=fecha,
                datos=DatosCotizacion(segmento="Minoristas", lista_cop=10000, neto_cop=8800, costo_cop=7000),
                autorizacion_previa="ausente", evidencia="Registro simulado",
            ))

    nuevo = Almacen(base_aislada)
    recuperada = SimulacionCotizaciones(nuevo)
    assert recuperada.estado_vendedor("V01").semanas_con_incidencia == list(fechas)
    assert recuperada.restriccion("V01").estado == "activa"
    assert recuperada.restriccion("V01").activa_desde == fechas[1]
    assert recuperada.obtener("C2").estado_comercial == "aceptada"
    assert recuperada.obtener("C2").revision_compromiso_pendiente
    assert nuevo.bitacora_integra()


def test_churn_recupera_la_tarea_tras_perder_la_respuesta_y_reiniciar(base_aislada, monkeypatch):
    almacen = Almacen(base_aislada)
    with almacen.transaccion():
        almacen.fecha_simulada = date(2026, 5, 26)
    app = FastAPI()
    app.include_router(crear_router_churn_simulado(almacen))
    cliente = TestClient(app)
    caso = "/simulacion/churn/C"
    assert cliente.post(f"{caso}/abrir").status_code == 200
    assert cliente.post(f"{caso}/eventos", json={"accion": "investigar"}).status_code == 200
    assert cliente.post(f"{caso}/eventos", json={
        "accion": "decidir", "version": 1, "decision": "aceptar", "usuario": "comercial.demo",
        "rol": "comercial", "motivo": "Procede el diagnóstico",
    }).status_code == 200
    aplicar = {"accion": "aplicar", "version": 1}

    guardar = almacen._repositorio.guardar

    def interrumpir_antes_de_confirmar(*args):
        guardar(*args)
        raise RuntimeError("Interrupción antes de confirmar la transacción")

    with monkeypatch.context() as fallo:
        fallo.setattr(almacen._repositorio, "guardar", interrumpir_antes_de_confirmar)
        cliente_con_fallo = TestClient(app, raise_server_exceptions=False)
        assert cliente_con_fallo.post(f"{caso}/eventos", json=aplicar).status_code == 500
    assert cliente.get(caso).json()["planes"][0]["tarea"] is None

    cliente.post(f"{caso}/eventos", json=aplicar)

    nuevo = Almacen(base_aislada)
    app_reiniciada = FastAPI()
    app_reiniciada.include_router(crear_router_churn_simulado(nuevo))
    cliente_reiniciado = TestClient(app_reiniciada)
    persistido = cliente_reiniciado.get(caso).json()
    reintento = cliente_reiniciado.post(f"{caso}/eventos", json=aplicar)
    assert reintento.status_code == 200
    assert reintento.json() == persistido
    assert persistido["planes"][0]["tarea"]["id"] == "CHURN-SIM-C:v1:contacto_diagnostico"
    assert persistido["planes"][0]["tarea"]["contacto"] is None
    assert sum(e.tipo == "churn_simulado_tarea_creada" for e in nuevo.bitacora) == 1
    assert sum(e.tipo == "churn_simulado_decision" for e in nuevo.bitacora) == 1
    assert nuevo.bitacora_integra()


def test_cartera_reintenta_pago_e_intento_confirmado_tras_reinicio(base_aislada):
    almacen = Almacen(base_aislada)
    with almacen.transaccion():
        almacen.fecha_simulada = date(2026, 5, 20)
    app = FastAPI()
    app.include_router(crear_router_cartera_simulada(almacen))
    cliente = TestClient(app)
    caso = "/simulacion/cartera/C1"
    assert cliente.post(f"{caso}/abrir").status_code == 200
    comercial = {"rol": "comercial", "usuario": "V01"}
    pago = {"accion": "verificar_pago", "rol": "cartera", "usuario": "C01",
            "pago": {"pago_id": "P1", "factura_id": "FACTURA-SIM-A", "importe_cop": 240_000,
                     "fecha_efectiva": "2026-05-20"}}
    assert cliente.post(f"{caso}/eventos", json=pago).status_code == 200
    assert cliente.post(f"{caso}/eventos", json={
        "accion": "preparar", **comercial, "terminos": {"forma_pago": "credito", "importe_con_iva_cop": 120_000},
    }).status_code == 200
    confirmar = {"accion": "confirmar", **comercial, "version": 1, "intento_id": "I1"}
    cliente.post(f"{caso}/eventos", json=confirmar)

    nuevo = Almacen(base_aislada)
    app_reiniciada = FastAPI()
    app_reiniciada.include_router(crear_router_cartera_simulada(nuevo))
    cliente_reiniciado = TestClient(app_reiniciada)
    cliente_reiniciado.post(f"{caso}/eventos", json=pago)
    respuesta = cliente_reiniciado.post(f"{caso}/eventos", json=confirmar)
    assert respuesta.status_code == 200
    estado = respuesta.json()
    assert estado["caso"]["episodios"][0]["estado"] == "en_observacion"
    assert estado["caso"]["pedido"]["confirmado"] == estado["resultado_intento"]
    assert estado["resultado_intento"]["resultado"] == "confirmado"
    assert sum(e.tipo == "cartera_simulada_verificar_pago" for e in nuevo.bitacora) == 1
    assert sum(e.tipo == "cartera_simulada_observacion_iniciada" for e in nuevo.bitacora) == 1
    assert sum(e.tipo == "cartera_simulada_intento_confirmar" for e in nuevo.bitacora) == 1
    assert nuevo.bitacora_integra()


def test_quiebre_persiste_el_compromiso_y_recupera_el_reintento(base_aislada, monkeypatch):
    from datos.quiebre_simulado import instante

    def cliente_de(almacen):
        app_quiebre = FastAPI()
        app_quiebre.include_router(crear_router_quiebre_simulado(almacen))
        return TestClient(app_quiebre, raise_server_exceptions=False)

    caso = "/simulacion/quiebre/persistencia"
    original = Almacen(base_aislada)
    cliente = cliente_de(original)

    def enviar(cliente_api, accion, rol, **datos):
        return cliente_api.post(f"{caso}/eventos", json={
            "accion": accion, "id_evento": accion, "rol": rol, "usuario": f"{rol}.demo", "motivo": "Prueba", **datos,
        })

    assert cliente.post(f"{caso}/abrir").status_code == 200
    assert cliente.post(f"{caso}/avanzar", json={"hasta": instante(1, 13).isoformat()}).status_code == 200
    assert enviar(cliente, "escalar_sobrecosto", "compras").status_code == 200
    assert enviar(cliente, "aprobar_sobrecosto", "gerencia").status_code == 200
    assert cliente.post(f"{caso}/avanzar", json={"hasta": instante(2, 9).isoformat()}).status_code == 200
    assert enviar(cliente, "validar_ruta", "logistica", pedido_id="PED-01", ruta_id="ruta_original").status_code == 200

    registrar_original = original.registrar

    def interrumpir(tipo, alerta, datos):
        if tipo == "quiebre_simulado_comprometer":
            raise RuntimeError("Fallo antes de confirmar el compromiso")
        return registrar_original(tipo, alerta, datos)

    monkeypatch.setattr(original, "registrar", interrumpir)
    assert enviar(cliente, "comprometer", "comercial", pedido_id="PED-01").status_code == 500
    segundo = Almacen(base_aislada)
    reiniciado = cliente_de(segundo)
    previo = reiniciado.get(caso).json()
    assert previo["pedidos"]["PED-01"]["compromisos"] == [] and previo["saldo_asignable"]["A"] == 20
    assert enviar(reiniciado, "comprometer", "comercial", pedido_id="PED-01").status_code == 200

    tercero = Almacen(base_aislada)
    recuperado = cliente_de(tercero)
    final = recuperado.get(caso).json()
    assert final["pedidos"]["PED-01"]["asignadas"] == 20 and final["saldo_asignable"]["A"] == 0
    assert enviar(recuperado, "comprometer", "comercial", pedido_id="PED-01").json() == final
    relevantes = [e for e in tercero.bitacora if e.alert_id == "QUIEBRE-SIM-persistencia"]
    assert tercero.bitacora_integra()
    assert sum(e.tipo == "quiebre_simulado_comprometer" for e in relevantes) == 1


def test_retencion_confirma_y_recupera_sin_duplicar_la_asignacion(base_aislada, monkeypatch):
    from plataforma.retencion_simulada import crear_router as crear_router_retencion
    from tests.test_retencion_simulada import avanzar, cotizar, enviar, pedido, resultado

    def cliente_de(almacen):
        app_retencion = FastAPI()
        app_retencion.include_router(crear_router_retencion(almacen))
        return TestClient(app_retencion, raise_server_exceptions=False)

    original = Almacen(base_aislada)
    cliente = cliente_de(original)
    cotizar(cliente)
    avanzar(cliente, 2, 11, 30)
    registrar_original = original.registrar

    def interrumpir(tipo, alerta, datos):
        if tipo == "retencion_simulada_confirmar_pedido":
            raise RuntimeError("Fallo tras registrar la asignación y antes de confirmar el pedido")
        return registrar_original(tipo, alerta, datos)

    monkeypatch.setattr(original, "registrar", interrumpir)
    assert enviar(cliente, "confirmar_pedido", "comercial", version=1).status_code == 500

    reinicio = cliente_de(Almacen(base_aislada))
    previo = resultado(reinicio.get("/simulacion/retencion/caso"))
    assert pedido(previo)["asignadas"] == 0 and previo["abastecimiento"]["saldo_asignable"]["A"] == 20
    confirmado = resultado(enviar(reinicio, "confirmar_pedido", "comercial", version=1))

    persistido = Almacen(base_aislada)
    recuperado = cliente_de(persistido)
    assert resultado(enviar(recuperado, "confirmar_pedido", "comercial", version=1)) == confirmado
    assert pedido(confirmado)["asignadas"] == 20
    assert persistido.bitacora_integra()
    assert sum(e.tipo == "retencion_abastecimiento_comprometer" for e in persistido.bitacora) == 1
    assert sum(e.tipo == "retencion_simulada_confirmar_pedido" for e in persistido.bitacora) == 1


def test_abonos_reversion_recaida_y_vigencia_sql(base_aislada):
    from agentes.escenarios import bases_cartera
    from agentes.riesgo_mora import HISTORIAL_FACTURAS, agrupar, variables
    from agentes.vigencia import huella_cartera
    from vigia.cartera import detectar_cartera
    from vigia.resultados import RECUPERACION_MORA
    import numpy as np

    inicio, corte = date(2026, 3, 1), date(2026, 3, 8)
    with psycopg.connect(base_aislada, autocommit=True) as c:
        c.execute("""
            CREATE SCHEMA centinela;
            CREATE TABLE centinela.v_facturas AS SELECT 'C1'::text cliente_id, 'F1'::text factura_id,
                date '2026-01-01' fecha_factura, date '2026-01-31' fecha_vencimiento, 100::numeric valor_total;
            CREATE TABLE centinela.v_clientes_credito AS SELECT 'C1'::text cliente_id, 'Mayorista'::text segmento,
                30 plazo_dias, 200::numeric cupo_credito;
            CREATE TABLE centinela.v_pagos(factura_id text, fecha_pago date, valor numeric);
        """)
        almacen = Almacen(ejemplos=False)
        almacen.fecha_simulada = corte
        def barrer():
            return almacen.detectar(lambda dia: detectar_cartera(c, dia))

        def recuperado():
            return c.execute(RECUPERACION_MORA, dict(cliente_id="C1", ejecucion=inicio, corte=corte)).fetchone()

        [a] = barrer()
        version = huella_cartera(bases_cartera(c, a))
        assert version == huella_cartera(bases_cartera(c, a))
        c.execute("INSERT INTO centinela.v_pagos VALUES ('F1','2026-03-04',10), ('F1','2026-03-12',100)")
        assert recuperado() == (1, 0, 100, 10, 10)
        assert version != huella_cartera(bases_cartera(c, a))
        assert not barrer()
        h = agrupar(c.execute(HISTORIAL_FACTURAS, dict(corte=corte, ventana=365)).fetchall())["C1"]
        assert list(variables(h, np.array([inicio.toordinal(), corte.toordinal()]))[:, 4]) == [50, 45]
        c.execute("INSERT INTO centinela.v_pagos VALUES ('F1','2026-02-12',20), ('F1','2026-03-05',30)")
        assert recuperado() == (1, 0, 80, 40, 50)
        c.execute("INSERT INTO centinela.v_pagos VALUES ('F1','2026-03-06',50)")
        assert recuperado() == (1, 1, 80, 80, 100)
        assert not barrer() and a.fin_senal == corte
        almacen._restaurar(almacen._snapshot())
        c.execute("INSERT INTO centinela.v_pagos VALUES ('F1','2026-03-07',-50)")
        assert recuperado() == (1, 0, 80, 40, 50)
        [nueva] = barrer()
        assert nueva.alert_id != a.alert_id and a.alert_id in nueva.relacionadas
        assert not barrer()
        from agentes.consultas import TENDENCIA_DIAS_PAGO

        def tendencia():
            return c.execute(TENDENCIA_DIAS_PAGO, dict(cliente_id="C1", corte=date(2026, 3, 9))).fetchall()

        assert tendencia() == []
        c.execute("INSERT INTO centinela.v_pagos VALUES ('F1','2026-03-08',40), ('F1','2026-03-09',10)")
        assert tendencia() == [('2026-01', 66, 1)]
        c.execute("INSERT INTO centinela.v_pagos VALUES ('F1','2026-03-08',-10)")
        assert tendencia() == [('2026-01', 67, 1)]
