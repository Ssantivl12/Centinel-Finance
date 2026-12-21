"""Ventas bajo costo: notificación inmediata por vendedor, causa sin culpar a quien no fue, mini informe verificado."""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from agentes.acciones import filas, por_nombre
from agentes.errores import FalloAgente
from agentes.informe import informar, redactar
from datos import bajo_costo as b
from datos.clientes import Snapshot
from plataforma.app import almacen
from tests.falsos import ClaudeFalso
from vigia import bajo_costo as vigia

DIA = date(2026, 9, 2)
CIUDAD = {"V01": "Cali", "V02": "Cali", "V03": "Cali", "V04": "Cali"}


class Datos:
    """Minoristas (tope 10%) con lista 100 y costo 60; todos venden a diario con 5% de descuento."""

    def __init__(self):
        self.pedidos, self.lineas, self.n = [], [], 0
        dia = date(2026, 8, 1)
        while dia <= date(2026, 9, 30):
            for v in CIUDAD:
                self.linea(dia, v)
            dia += timedelta(days=1)

    def linea(self, dia, vendedor, descuento=5.0, precio=100.0, costo=60.0, cantidad=10, sku="P1"):
        self.n += 1
        pedido = {"pedido_id": f"PED-{self.n}", "fecha": dia.isoformat(), "cliente_id": f"C-{vendedor}",
                  "vendedor_id": vendedor, "ciudad": CIUDAD[vendedor], "estado": "Facturado", "canal": "Televenta"}
        self.pedidos.append(pedido)
        self.lineas.append({**pedido, "sku": sku, "linea": "Aseo", "clase_abc": "A", "proveedor_id": "PR1",
                            "cantidad": cantidad, "precio_lista": 100.0, "precio_unitario": precio,
                            "descuento_pct": descuento, "aprobacion_especial": "N",
                            "valor_neto": round(cantidad*precio*(1-descuento/100)), "costo_unitario": costo})

    def snapshot(self, corte):
        clientes = [{"cliente_id": f"C-{v}", "segmento": "Minoristas", "vendedor_id": v, "ciudad": c,
                     "fecha_alta": "2025-01-01", "plazo_dias": 30, "cupo_credito": 1000000} for v, c in CIUDAD.items()]
        precios = [{"sku": s, "fecha_vigencia": "2025-10-01", "precio_lista": 100.0} for s in ("P1", "P2")]
        return Snapshot(corte, [p for p in self.pedidos if p["fecha"] <= str(corte)],
                        [l for l in self.lineas if l["fecha"] <= str(corte)], clientes, precios=precios)


@pytest.fixture
def datos():
    d = Datos()
    d.linea(DIA, "V01", descuento=0, precio=50.0)
    d.linea(DIA, "V02", descuento=0, precio=50.0)
    d.linea(DIA, "V03", descuento=45.0)
    d.linea(DIA, "V04", descuento=5.0, costo=98.0, sku="P2")
    return d


def test_causas_clasificadas_con_la_politica(datos):
    hoy = b.ventas_del_dia(datos.snapshot(DIA)).set_index("vendedor_id")
    assert hoy.loc["V01", "causa"] == "precio_fuera_de_lista" and hoy.loc["V01", "perdida_cop"] == 100
    assert hoy.loc["V03", "causa"] == "descuento_sobre_tope" and hoy.loc["V03", "perdida_cop"] == 50
    assert hoy.loc["V04", "causa"] == "lista_no_cubre_costo" and hoy.loc["V04", "perdida_cop"] == 30
    assert b.ventas_del_dia(datos.snapshot(date(2025, 12, 31))).empty


def test_hechos_dicen_quien_cuanto_y_si_es_mucho(datos):
    consultas = {q.query_id: q for q in b.hechos(datos.snapshot(DIA), "V01", DIA)}
    r = filas(por_nombre(consultas, "resumen_bajo_costo_vendedor"))[0]
    assert r["perdida_dia_cop"] == 100 and r["otros_vendedores_mismo_precio"] == "V02"
    assert r["lineas_atribuibles_al_vendedor"] == 1 and r["vendedores_activos"] == 4
    assert r["margen_30d_cop"] == 30*350-100
    assert r["perdida_dia_pct_margen_30d"] == round(100*100/r["margen_30d_cop"], 2) and r["gravedad"] == "baja"


def test_toda_perdida_notifica_al_gerente_sin_culpar_por_lista_desactualizada(datos):
    almacen.fecha_simulada = DIA
    nuevas = vigia.barrer(almacen, datos.snapshot(DIA))
    alertas = {almacen.alertas[i].entidad.entidad_id: almacen.alertas[i] for i in nuevas}
    assert set(alertas) == {"V01", "V02", "V03", "V04"}
    assert all(a.bandeja == "bandeja" and a.impacto.tipo_impacto == "perdida_realizada" for a in alertas.values())
    assert "la lista no cubre el costo" in alertas["V04"].titulo
    assert alertas["V01"].informe.generado_por == "plantilla" and "V02 usó el mismo precio" in alertas["V01"].informe.quien
    assert "Comercial debe revisar el precio" in alertas["V04"].informe.quien
    assert sum(e.tipo == "notificacion_gerente" for e in almacen.bitacora) == 4
    assert vigia.barrer(almacen, datos.snapshot(DIA)) == []


def test_otra_venta_actualiza_el_mismo_expediente_y_cierra_sin_repetir(datos):
    datos.linea(DIA+timedelta(days=1), "V01", descuento=0, precio=50.0)
    almacen.fecha_simulada = DIA
    [primera] = [i for i in vigia.barrer(almacen, datos.snapshot(DIA)) if almacen.alertas[i].entidad.entidad_id == "V01"]
    almacen.fecha_simulada = DIA+timedelta(days=1)
    assert vigia.barrer(almacen, datos.snapshot(DIA+timedelta(days=1))) == []
    alerta = almacen.alertas[primera]
    assert alerta.impacto.monto_cop == 200 and "acumula $ 200" in alerta.titulo
    dia = DIA+timedelta(days=1+b.DIAS_CIERRE)
    vigia.barrer(almacen, datos.snapshot(dia))
    assert alerta.estado_episodio == "en_observacion"


def _consultas(datos):
    return {q.query_id: q for q in b.hechos(datos.snapshot(DIA), "V01", DIA)}


def _informe(**kw):
    base = {"titular": "V01 vendió bajo la lista y la empresa perdió $ 100.",
            "que_paso": "Facturó P1 a $ 50 con lista de $ 100.", "quien": "V01, posiblemente por un precio mal cargado.",
            "gravedad": "Gravedad baja.", "aporte_del_vendedor": "Es un vendedor con margen positivo.",
            "que_hacer": ["Confirmar la aprobación escrita de la Gerencia General."]}
    return {**base, **kw}


def test_claude_redacta_con_cifras_verificadas(datos):
    claude = ClaudeFalso({"InformeLLM": [_informe()]})
    informe = redactar(_consultas(datos), claude)
    assert informe.generado_por == "claude" and informe.cifras_verificadas >= 3
    assert "precio mal cargado" in claude.llamadas[0]["sistema"]


def test_cifra_inventada_reintenta_y_si_insiste_queda_la_plantilla(datos):
    claude = ClaudeFalso({"InformeLLM": [_informe(titular="Perdió $ 999.999."), _informe()]})
    assert redactar(_consultas(datos), claude).generado_por == "claude"
    assert len(claude.llamadas) == 2 and "999.999" in claude.llamadas[1]["mensajes"][-1]["content"]
    terco = ClaudeFalso({"InformeLLM": [_informe(titular="Perdió $ 999.999.")]*2})
    assert redactar(_consultas(datos), terco).generado_por == "plantilla"
    caido = ClaudeFalso({"InformeLLM": [FalloAgente("modelo_no_disponible", "sin red")]})
    assert redactar(_consultas(datos), caido).generado_por == "plantilla"


def test_la_tarea_en_segundo_plano_guarda_el_informe_de_claude(datos):
    almacen.fecha_simulada = DIA
    [ident] = [i for i in vigia.barrer(almacen, datos.snapshot(DIA)) if almacen.alertas[i].entidad.entidad_id == "V01"]
    informar(almacen, ident, ClaudeFalso({"InformeLLM": [_informe()]}))
    assert almacen.alertas[ident].informe.generado_por == "claude"
    assert [e for e in almacen.bitacora if e.tipo == "informe_gerente_redactado"]


def test_api_no_manda_la_notificacion_a_agentes_y_el_gerente_la_marca_revisada(monkeypatch, datos):
    from plataforma import app as api
    monkeypatch.setattr(api, "fuente", lambda corte: datos.snapshot(corte))
    monkeypatch.setattr(api, "orquestador", type("Orq", (), {"soporta": lambda self, a: a.tipo != "venta_bajo_costo",
                                                             "analizar": lambda self, ident: None})())
    monkeypatch.setattr(api.vigia_quiebre, "barrer", lambda almacen, snapshot: [])
    almacen.fecha_simulada = DIA
    cliente = TestClient(api.app)
    creadas = cliente.post("/simulacion/evaluar").json()["alertas_creadas"]
    ident = next(i for i in creadas if almacen.alertas[i].tipo == "venta_bajo_costo" and almacen.alertas[i].bandeja == "bandeja")
    assert almacen.alertas[ident].estado == "nueva"
    version = almacen.alertas[ident].informe.generado_en.isoformat()
    assert cliente.post(f"/alertas/{ident}/revisada", json={"usuario": "cfo.demo", "rol": "gerencia"}).status_code == 422
    r = cliente.post(f"/alertas/{ident}/revisada", json={"informe_generado_en": version, "usuario": "cfo.demo", "rol": "gerencia", "nota": "Hablé con V01"})
    assert r.status_code == 200 and r.json()["estado_episodio"] == "cerrado"
    assert cliente.post(f"/alertas/{ident}/revisada", json={"informe_generado_en": version, "usuario": "x", "rol": "comercial"}).status_code == 403


def _de_vendedor(vendedor="V01"):
    return next(a for a in almacen.alertas.values() if a.tipo == 'venta_bajo_costo' and a.entidad.entidad_id == vendedor)


def test_segunda_venta_del_mismo_dia_avisa_y_no_repite_por_cambios_ajenos(datos):
    almacen.fecha_simulada = DIA
    vigia.barrer(almacen, datos.snapshot(DIA))
    alerta = _de_vendedor()
    primera_version = alerta.informe.generado_en
    datos.linea(DIA, "V01", precio=40, descuento=0)
    assert vigia.barrer(almacen, datos.snapshot(DIA)) == []
    assert alerta.impacto.monto_cop == 300
    assert alerta.informe.generado_en != primera_version
    avisos = [e for e in almacen.bitacora if e.tipo == 'notificacion_gerente' and e.alert_id == alerta.alert_id]
    assert len(avisos) == 2 and avisos[-1].datos['perdida_dia_cop'] == 300
    datos.linea(DIA, "V02")
    vigia.barrer(almacen, datos.snapshot(DIA))
    assert len([e for e in almacen.bitacora if e.tipo == 'notificacion_gerente']) == 5


def test_revisar_y_restaurar_no_reabre_las_mismas_ventas_pero_si_una_nueva(datos):
    from plataforma import app as api
    almacen.fecha_simulada = DIA
    vigia.barrer(almacen, datos.snapshot(DIA))
    alerta = _de_vendedor()
    cliente = TestClient(api.app)
    entrada = {'usuario': 'gerente', 'rol': 'gerencia', 'nota': 'Revisado con Comercial',
               'informe_generado_en': alerta.informe.generado_en.isoformat()}
    assert cliente.post(f'/alertas/{alerta.alert_id}/revisada', json=entrada).status_code == 200
    almacen._restaurar(almacen._snapshot())
    assert vigia.barrer(almacen, datos.snapshot(DIA)) == []
    assert _de_vendedor().estado_episodio == 'cerrado'
    datos.linea(DIA, 'V01', precio=40, descuento=0)
    vigia.barrer(almacen, datos.snapshot(DIA))
    vigente = _de_vendedor()
    assert vigente.alert_id == alerta.alert_id and vigente.estado_episodio == 'activo'
    assert vigente.cierre_fecha is None and vigente.cierre_motivo is None
    assert vigente.impacto.monto_cop == 300
    assert any(e.tipo == 'notificacion_revisada' and e.datos['nota'] == entrada['nota'] for e in almacen.bitacora)


def test_nueva_venta_despues_de_revision_en_otro_dia_abre_episodio(datos):
    from plataforma import app as api
    almacen.fecha_simulada = DIA
    vigia.barrer(almacen, datos.snapshot(DIA))
    anterior = _de_vendedor()
    TestClient(api.app).post(f'/alertas/{anterior.alert_id}/revisada', json={'usuario': 'gerente', 'rol': 'gerencia',
        'informe_generado_en': anterior.informe.generado_en.isoformat()})
    datos.linea(DIA+timedelta(days=1), 'V01', precio=40, descuento=0)
    almacen.fecha_simulada += timedelta(days=1)
    [nuevo] = vigia.barrer(almacen, datos.snapshot(almacen.fecha_simulada))
    assert nuevo != anterior.alert_id and almacen.alertas[nuevo].impacto.monto_cop == 200
    assert anterior.estado_episodio == 'cerrado' and anterior.impacto.monto_cop == 100


def test_facturado_excluye_canceladas_pendientes_empate_y_ventas_futuras():
    d = Datos()
    for estado in ('Cancelado', 'Pendiente de despacho'):
        d.linea(DIA, 'V01', precio=40, descuento=0)
        d.pedidos[-1]['estado'] = d.lineas[-1]['estado'] = estado
    d.linea(DIA, 'V01', precio=60, descuento=0)
    d.linea(DIA+timedelta(days=1), 'V01', precio=40, descuento=0)
    assert b.ventas_del_dia(d.snapshot(DIA)).empty
    assert len(b.ventas_del_dia(d.snapshot(DIA+timedelta(days=1)))) == 1


def test_sin_lista_o_segmento_no_inventa_causa_y_margen_cero_es_serializable():
    d = Datos()
    d.pedidos.clear(); d.lineas.clear()
    d.linea(DIA, 'V01', precio=0, descuento=0)
    s = d.snapshot(DIA)
    s.precios = []
    s.clientes['C-V01']['segmento'] = 'Desconocido'
    consultas = {q.query_id: q for q in b.hechos(s, 'V01', DIA)}
    r = filas(por_nombre(consultas, 'resumen_bajo_costo_vendedor'))[0]
    assert r['causa_principal'] == 'por_verificar' and r['margen_30d_pct'] is None
    assert r['perdida_episodio_pct_margen_30d'] is None and r['gravedad'] == 'alta'
    [ident] = vigia.barrer(almacen, s)
    assert 'null' in almacen.alertas[ident].model_dump_json()
    assert all(m.nombre != 'perdida_episodio_pct_margen_30d' for m in almacen.alertas[ident].metricas)


def test_no_necesita_politica_para_detectar_una_perdida():
    d = Datos()
    dia = date(2025, 12, 30)
    d.linea(dia, 'V01', precio=50, descuento=0)
    [ident] = vigia.barrer(almacen, d.snapshot(dia))
    assert almacen.alertas[ident].impacto.monto_cop == 100
    assert almacen.alertas[ident].politica_refs == []


def test_api_inmediata_no_invoca_otros_detectores_y_publica_antes_del_modelo(monkeypatch, datos):
    from plataforma import app as api
    from agentes import informe as modulo_informe
    almacen.fecha_simulada = DIA
    monkeypatch.setattr(api, 'fuente', lambda corte: datos.snapshot(corte))
    monkeypatch.setattr(api, 'orquestador', None)
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'clave-falsa-de-prueba')
    publicados = []
    monkeypatch.setattr(almacen, 'publicar', lambda tipo, datos: publicados.append((tipo, datos)))
    class Inmediato(ClaudeFalso):
        def estructurado(self, **kw):
            assert len([e for e in publicados if e[0] == 'notificacion']) == 4
            assert not getattr(almacen._local, 'activa', False)
            return super().estructurado(**kw)
    texto = _informe(titular='Venta con pérdida registrada.', que_paso='Venta facturada bajo costo.',
                     quien='Vendedor registrado en el pedido.', aporte_del_vendedor='El margen bruto aporta contexto.')
    claude = Inmediato({'InformeLLM': [texto] * 4})
    monkeypatch.setattr(modulo_informe, 'cliente_configurado', lambda: claude)
    monkeypatch.setattr(api, '_barrer_todo', lambda _: pytest.fail('No debe ejecutar el barrido general'))
    cliente = TestClient(api.app)
    r = cliente.post('/ventas/evaluar')
    assert r.status_code == 200 and len(r.json()['alertas_creadas']) == 4
    assert len(claude.llamadas) == 4
    assert all(t['estado'] == 'completado' for t in almacen.trabajos.values())
    assert cliente.post('/ventas/evaluar').json()['alertas_creadas'] == []
    assert len(claude.llamadas) == 4


def test_api_sin_fuente_y_revision_con_version_obsoleta(monkeypatch, datos):
    from plataforma import app as api
    cliente = TestClient(api.app)
    monkeypatch.setattr(api, 'fuente', None)
    assert cliente.post('/ventas/evaluar').status_code == 503
    almacen.fecha_simulada = DIA
    vigia.barrer(almacen, datos.snapshot(DIA))
    alerta = _de_vendedor()
    version = alerta.informe.generado_en.isoformat()
    datos.linea(DIA, 'V01', precio=40, descuento=0)
    vigia.barrer(almacen, datos.snapshot(DIA))
    r = cliente.post(f'/alertas/{alerta.alert_id}/revisada', json={
        'usuario': 'gerente', 'rol': 'gerencia', 'informe_generado_en': version})
    assert r.status_code == 409 and alerta.estado_episodio == 'activo'


def test_informe_obsoleto_no_sobrescribe_nueva_venta(datos):
    almacen.fecha_simulada = DIA
    vigia.barrer(almacen, datos.snapshot(DIA))
    alerta = _de_vendedor()
    class VentaDuranteRedaccion(ClaudeFalso):
        def estructurado(self, **kw):
            datos.linea(DIA, 'V01', precio=40, descuento=0)
            vigia.barrer(almacen, datos.snapshot(DIA))
            return super().estructurado(**kw)
    informar(almacen, alerta.alert_id, VentaDuranteRedaccion({'InformeLLM': [_informe()]}))
    assert alerta.informe.generado_por == 'plantilla' and '$ 300' in alerta.informe.titular


def test_perdidas_no_se_presentan_como_dinero_en_riesgo(datos):
    from plataforma import app as api
    almacen.alertas.clear()
    almacen.fecha_simulada = DIA
    vigia.barrer(almacen, datos.snapshot(DIA))
    r = TestClient(api.app).get('/alertas?tipo=venta_bajo_costo').json()
    assert r['total_en_riesgo_cop'] == 0 and len(r['alertas']) == 4


def test_no_acepta_otro_vendedor_ni_precios_de_producto_como_aporte(datos):
    otro = ClaudeFalso({'InformeLLM': [_informe(quien='V99 hizo esta venta.')] * 2})
    assert redactar(_consultas(datos), otro).generado_por == 'plantilla'
    cifra_cruzada = ClaudeFalso({'InformeLLM': [_informe(aporte_del_vendedor='Aportó $ 50 de margen bruto.')] * 2})
    assert redactar(_consultas(datos), cifra_cruzada).generado_por == 'plantilla'


def test_cola_restaurada_redacta_sin_orquestador_y_fallo_no_gasta_de_nuevo(monkeypatch, datos):
    from agentes import informe as modulo_informe
    from plataforma.trabajos import procesar_uno
    from plataforma import app as api
    almacen.fecha_simulada = DIA
    vigia.barrer(almacen, datos.snapshot(DIA))
    alerta = _de_vendedor()
    almacen.encolar('informar', alerta.alert_id, {'version': alerta.informe.generado_en.isoformat()})
    almacen._restaurar(almacen._snapshot())
    caido = ClaudeFalso({'InformeLLM': [FalloAgente('modelo_no_disponible', 'sin red')]})
    monkeypatch.setattr(modulo_informe, 'cliente_configurado', lambda: caido)
    assert procesar_uno(almacen, None)
    assert _de_vendedor().informe.generado_por == 'plantilla' and _de_vendedor().informe.redaccion_intentada
    assert not procesar_uno(almacen, None)
    almacen.alertas = {alerta.alert_id: _de_vendedor()}
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'clave-falsa-de-prueba')
    monkeypatch.setattr(api, 'fuente', lambda corte: datos.snapshot(corte))
    monkeypatch.setattr(api, 'orquestador', None)
    datos.lineas = [l for l in datos.lineas if l['vendedor_id'] == 'V01']
    assert TestClient(api.app).post('/ventas/evaluar').status_code == 200
    assert len(caido.llamadas) == 1


def test_gpt_redacta_informe_y_conserva_autoria(datos):
    import json
    from tests.test_gpt import simulado, mensaje
    modelo = simulado(lambda solicitud: mensaje(json.dumps(_informe())))
    informe = redactar(_consultas(datos), modelo)
    assert informe.generado_por == 'openai'
    assert informe.cifras_verificadas >= 3 and informe.costo_usd > 0
