"""Pricing: ganancia histórica, curva global, censura, causalidad temporal y límites."""
from datetime import date
import json
import shutil

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from contratos.pricing import SolicitudPricing
from pricing.datos import DatosInsuficientes, DatosPricing, contexto_futuro, panel_diario
from pricing.modelo import ModeloDemanda, entrenar
from pricing.optimizador import simular

CORTE = date(2026,9,30)


@pytest.fixture
def datos():
    fechas = pd.date_range(end=CORTE,periods=140)
    ps,ls,stock = [],[],[]
    for sku in ('S1','S2'):
        for i,fecha in enumerate(fechas):
            ident = f'{sku}-{i}'
            ps.append(dict(pedido_id=ident,fecha=fecha,cliente_id='C1',ciudad='Bogotá',
                estado='Facturado',vendedor_id='V1',canal='Televenta'))
            ls.append(dict(pedido_id=ident,linea_n=1,sku=sku,cantidad=10,valor_neto=1000,
                precio_lista=100,precio_unitario=100,costo_unitario=50,descuento_pct=0))
            stock.append(dict(sku=sku,bodega_id='BOD-BOG',fecha=fecha,
                existencia_inicial=10000,existencia_final=9990,entradas=0,salidas=10))
    tablas = {'pedidos':pd.DataFrame(ps),'pedidos_detalle':pd.DataFrame(ls),
        'inventario_diario':pd.DataFrame(stock),
        'productos':pd.DataFrame([dict(sku=s,linea='Hogar',clase_abc='A',proveedor_id='PR1') for s in ('S1','S2')]),
        'clientes':pd.DataFrame([dict(cliente_id='C1',segmento='Mayoristas',fecha_alta='2025-01-01')]),
        'lista_precios':pd.DataFrame([dict(sku=s,fecha_vigencia='2025-01-01',precio_lista=100) for s in ('S1','S2')]),
        'costos_proveedor':pd.DataFrame([dict(sku=s,proveedor_id='PR1',fecha_vigencia='2025-01-01',costo_unitario=50) for s in ('S1','S2')]),
        'ref_margen_minimo_linea':pd.DataFrame([dict(linea='Hogar',margen_minimo_pct=25)])}
    return DatosPricing(CORTE,tablas)


class CurvaControlada:
    """Contrafactual de prueba: permite verificar la economía sin fiarse de un ajuste ML.

    Rango observado del índice de precio: 0,9 a 1,1 (precios 90 a 110 con lista de referencia 100).
    """
    def __init__(self,elasticidad=0):
        self.elasticidad = elasticidad
        self.metadata = {'entrenado_hasta':str(CORTE),'modelo_id':'prueba-global',
            'evaluacion':{'modelo':{'wape':.1},'baseline_media_28d':{'wape':.2}},
            'soporte_por_sku':{'S1':{'precio_indice_p05':.9,'precio_indice_p95':1.1,'niveles_lista':1,
                'variacion_precio_pct':5,'dias_con_venta':100,'error_horizonte_pct':5}}}

    def predecir(self, features):
        return 10*features.precio_indice.to_numpy()**(-self.elasticidad)


def solicitud(**kw):
    return SolicitudPricing(**{'sku':'S1','nuevo_costo':60,'fecha_corte':CORTE,**kw})


def quitar_ventas(datos, dias):
    ids = datos.tablas['pedidos'].loc[lambda p:p.fecha.isin(dias),'pedido_id']
    datos.tablas['pedidos_detalle'] = datos.tablas['pedidos_detalle'].loc[lambda d:~d.pedido_id.isin(ids)]


def test_viable_maximiza_ganancia_y_lee_margen_del_catalogo(datos):
    r = simular(datos,panel_diario(datos),CurvaControlada(),solicitud(elasticidad_referencia=0))
    assert r.estado == 'VIABLE' and r.precio_recomendado == 130 and r.porcentaje_aumento == pytest.approx(30)
    assert r.ganancia_actual == 14000 and r.ganancia_estimada == 19600
    assert r.demanda_actual == 280 and r.demanda_estimada == 280
    assert r.costo_anterior == 50 and r.caida_margen_pp == 10 and r.deterioro_margen
    assert r.precio_minimo_margen == 80
    assert r.precio_minimo_viable == 110 and r.aumento_minimo_viable_pct == pytest.approx(10)
    assert r.confianza.nivel == 'baja' and any('extrapolada' in m for m in r.confianza.motivos)
    datos.tablas['ref_margen_minimo_linea']['margen_minimo_pct'] = 60
    r = simular(datos,panel_diario(datos),CurvaControlada(),solicitud())
    assert r.estado == 'INVIABLE' and r.precio_minimo_margen == 150 and r.precio_recomendado is None
    assert 'margen' in r.motivo and r.precio_minimo_viable is None
    assert any('bajo el mínimo de la línea Hogar' in a for a in r.advertencias)


def test_referencia_operativa_no_rebaja_margen_documental(datos):
    datos.tablas['ref_margen_minimo_linea']['margen_minimo_pct'] = 10
    resultado = simular(datos, panel_diario(datos), CurvaControlada(), solicitud())
    assert resultado.margen_minimo_pct == 25
    assert resultado.precio_minimo_margen == 80
    assert any('se aplica el mayor: 25%' in a for a in resultado.advertencias)


def test_pricing_consume_regla_documental(datos, monkeypatch):
    monkeypatch.setattr('pricing.optimizador.margen_documental', lambda linea, corte: 40)
    resultado = simular(datos, panel_diario(datos), CurvaControlada(), solicitud())
    assert resultado.margen_minimo_pct == 40 and resultado.precio_minimo_margen == 100


def test_inviable_por_caida_demanda_no_recomienda_el_menos_malo(datos):
    r = simular(datos,panel_diario(datos),CurvaControlada(elasticidad=5),solicitud())
    assert r.estado == 'INVIABLE' and r.precio_recomendado is None
    assert r.ganancia_estimada < r.ganancia_actual
    assert 'caída estimada de demanda' in r.motivo
    assert all(b.demanda_estimada <= a.demanda_estimada for a,b in zip(r.escenarios,r.escenarios[1:]))


def test_elasticidad_de_referencia_gobierna_fuera_del_soporte(datos):
    p = panel_diario(datos)
    plana = simular(datos,p,CurvaControlada(),solicitud(nuevo_costo=65,elasticidad_referencia=0))
    elastica = simular(datos,p,CurvaControlada(),solicitud(nuevo_costo=65,elasticidad_referencia=6))
    assert plana.estado == 'VIABLE' and elastica.estado == 'INVIABLE'
    assert 'caída estimada de demanda' in elastica.motivo
    curva = elastica.curva
    assert curva.elasticidad_modelo == 0 and curva.peso_datos == pytest.approx(5/30)
    assert curva.elasticidad_usada == pytest.approx(6*(1-5/30))
    dentro = [e for e in elastica.escenarios if not e.extrapolado]
    fuera = [e for e in elastica.escenarios if e.extrapolado]
    assert dentro and all(e.demanda_estimada == 280 for e in dentro)
    assert fuera[-1].demanda_estimada == pytest.approx(280*(130/110)**-curva.elasticidad_usada)
    assert all(e.demanda_modelo == 280 for e in fuera)


def test_quiebre_no_se_lee_como_caida_de_demanda(datos):
    dias = pd.date_range(end=CORTE-pd.Timedelta(days=3),periods=5)
    inv = datos.tablas['inventario_diario']
    inv.loc[(inv.sku=='S1') & inv.fecha.isin(dias),['existencia_inicial','existencia_final']] = 0
    quitar_ventas(datos,dias)
    p = panel_diario(datos)
    assert not p[(p.sku=='S1') & p.fecha.isin(dias)].entrenable.any()
    r = simular(datos,p,CurvaControlada(),solicitud(elasticidad_referencia=0))
    assert r.unidades_vendidas_28d == 230 and r.demanda_actual == 280
    assert r.dias_censurados_stock == 5 and any('quiebre' in a for a in r.advertencias)


def test_stock_al_corte_advierte_pero_no_decide(datos):
    inv = datos.tablas['inventario_diario']
    inv.loc[(inv.sku=='S1') & (inv.fecha==pd.Timestamp(CORTE)),['existencia_inicial','existencia_final']] = 0
    p = panel_diario(datos)
    hoy = p[(p.sku=='S1') & (p.fecha==pd.Timestamp(CORTE))].iloc[0]
    assert hoy.censurado_stock and not hoy.entrenable
    r = simular(datos,p,CurvaControlada(),solicitud(elasticidad_referencia=0))
    assert r.estado == 'VIABLE' and r.demanda_estimada == 280
    assert r.stock_actual == 0 and r.cobertura_dias == 0
    assert any('abastecimiento' in a for a in r.advertencias)


def test_dias_sin_venta_con_stock_son_ceros_observados(datos):
    quitar_ventas(datos,[pd.Timestamp(CORTE)])
    p = panel_diario(datos)
    hoy = p[p.fecha==pd.Timestamp(CORTE)]
    assert hoy.entrenable.all() and (hoy.cantidad==0).all()
    assert (hoy.media_28d==10).all()


def test_precio_no_delata_si_hubo_venta(datos):
    datos.tablas['pedidos_detalle']['valor_neto'] = 900
    base = panel_diario(datos)
    quitar_ventas(datos,[pd.Timestamp(CORTE)])
    sin_venta = panel_diario(datos)
    corte = lambda p: p.loc[p.fecha==pd.Timestamp(CORTE),'precio_indice'].to_numpy()
    np.testing.assert_allclose(corte(base),.9)
    np.testing.assert_allclose(corte(sin_venta),corte(base))


def test_futuro_no_cambia_panel_ni_huella_ni_contexto(datos):
    tablas = {k:v.copy() for k,v in datos.tablas.items()}
    for nombre,campo in [('pedidos','fecha'),('inventario_diario','fecha'),
                         ('costos_proveedor','fecha_vigencia'),('lista_precios','fecha_vigencia')]:
        futuro = tablas[nombre].iloc[[-1]].copy()
        futuro[campo] = pd.Timestamp(CORTE)+pd.Timedelta(days=1)
        if nombre == 'pedidos': futuro['pedido_id'] = 'FUT'
        tablas[nombre] = pd.concat([tablas[nombre],futuro],ignore_index=True)
    linea = tablas['pedidos_detalle'].iloc[[-1]].assign(pedido_id='FUT',cantidad=999999)
    tablas['pedidos_detalle'] = pd.concat([tablas['pedidos_detalle'],linea],ignore_index=True)
    otro = DatosPricing(CORTE,tablas)
    assert otro.huella == datos.huella
    pd.testing.assert_frame_equal(panel_diario(datos),panel_diario(otro))


def test_lags_no_usan_ventas_del_mismo_dia(datos):
    original = panel_diario(datos)
    ids = datos.tablas['pedidos'].loc[lambda p:p.fecha==pd.Timestamp(CORTE),'pedido_id']
    datos.tablas['pedidos_detalle'].loc[lambda x:x.pedido_id.isin(ids),['cantidad','valor_neto']] = [10000,1]
    modificado = panel_diario(datos)
    columnas = ['media_7d','media_28d','descuento_28d','precio_indice','segmento_1_28d','canal_1_28d']
    pd.testing.assert_frame_equal(original[columnas],modificado[columnas])


def test_precio_efectivo_descuentos_y_piso_redondeado_hacia_arriba(datos):
    datos.tablas['pedidos_detalle']['valor_neto'] = 900
    r = simular(datos,panel_diario(datos),CurvaControlada(),solicitud(elasticidad_referencia=0))
    assert r.precio_actual == 90 and r.precio_lista_actual == 100
    assert r.precio_lista_sugerido >= r.precio_recomendado
    s = solicitud(nuevo_costo=60.001)
    r = simular(datos,panel_diario(datos),CurvaControlada(),s)
    assert r.precio_minimo_margen == 80.01
    assert all(e.margen_pct >= 25 for e in r.escenarios if e.cumple_margen)


def test_inventario_faltante_al_corte_es_falta_de_evidencia(datos):
    datos.tablas['inventario_diario'] = datos.tablas['inventario_diario'].loc[lambda x:x.fecha != pd.Timestamp(CORTE)]
    with pytest.raises(DatosInsuficientes,match='inventario'):
        simular(datos,panel_diario(datos),CurvaControlada(),solicitud())


def test_modelo_futuro_se_rechaza_y_oscilaciones_se_declaran(datos):
    modelo = CurvaControlada(); modelo.metadata['entrenado_hasta'] = '2026-10-01'
    with pytest.raises(DatosInsuficientes,match='posteriores'):
        simular(datos,panel_diario(datos),modelo,solicitud())
    r = simular(datos,panel_diario(datos),CurvaControlada(-1),solicitud())
    assert r.curva.ajuste_monotonia and r.confianza.nivel == 'baja'
    assert all(e.demanda_estimada == 280 for e in r.escenarios if not e.extrapolado)
    assert r.escenarios[-1].demanda_modelo > r.escenarios[-1].demanda_estimada


def test_entrenamiento_global_catboost_y_roundtrip_sin_pickle(datos,tmp_path):
    ds = datos.tablas['pedidos_detalle']
    ds.loc[ds.sku=='S2',['cantidad','valor_neto']] = [20,2000]
    p = panel_diario(datos)
    modelo = entrenar(datos,p,iteraciones=8,profundidad=3)
    meta = modelo.metadata
    assert meta['sku_entrenados'] == 2 and meta['evaluacion']['sku_evaluados'] == 2
    assert meta['evaluacion']['inicio_validacion'] < meta['evaluacion']['origen'] < str(CORTE)
    modelo.guardar(tmp_path/'2026-09-30')
    recuperado = ModeloDemanda.cargar(tmp_path/'2026-09-30')
    base = contexto_futuro(p,'S1',CORTE,7,100)
    caro = contexto_futuro(p,'S1',CORTE,7,130)
    assert np.all(recuperado.predecir(caro) <= recuperado.predecir(base)+1e-7)
    assert np.all(recuperado.predecir(base) >= 0)
    np.testing.assert_allclose(modelo.predecir(base),recuperado.predecir(base))
    shutil.copytree(tmp_path/'2026-09-30',tmp_path/'2026-10-15')
    posterior = tmp_path/'2026-10-15'/'metadata.json'
    posterior.write_text(json.dumps({**meta,'entrenado_hasta':'2026-10-15'}),encoding='utf-8')
    assert ModeloDemanda.para_corte(tmp_path,CORTE).metadata['entrenado_hasta'] == str(CORTE)
    assert ModeloDemanda.para_corte(tmp_path,date(2026,10,20)).metadata['entrenado_hasta'] == '2026-10-15'
    with pytest.raises(FileNotFoundError):
        ModeloDemanda.para_corte(tmp_path,date(2026,9,1))
    (tmp_path/'2026-09-30'/'modelo.cbm').write_bytes(b'alterado')
    with pytest.raises(DatosInsuficientes,match='manifiesto'):
        ModeloDemanda.cargar(tmp_path/'2026-09-30')


def test_api_registra_simulacion_y_rechaza_corte_y_valores(monkeypatch,datos):
    from plataforma import app as api
    from pricing import servicio
    resultado = simular(datos,panel_diario(datos),CurvaControlada(),solicitud(elasticidad_referencia=0))
    monkeypatch.setattr(servicio,'simular_configurado',lambda solicitud:resultado)
    api.almacen.fecha_simulada = CORTE
    cliente = TestClient(api.app)
    body = solicitud().model_dump(mode='json')
    r = cliente.post('/pricing/simular',json=body)
    assert r.status_code == 200 and r.json()['estado'] == 'VIABLE'
    assert r.json()['consulta_id'] in api.almacen.consultas
    assert api.almacen.bitacora[-1].tipo == 'pricing_simulado'
    assert not api.almacen.sandbox
    assert cliente.post('/pricing/simular',json={**body,'fecha_corte':'2026-09-29'}).status_code == 409
    assert cliente.post('/pricing/simular',json={**body,'nuevo_costo':0}).status_code == 422
    assert cliente.post('/pricing/simular',json={**body,'aumento_max_pct':-1}).status_code == 422
    assert cliente.post('/pricing/simular',json={**body,'elasticidad_referencia':7}).status_code == 422


def test_api_modelo_no_preparado_es_503(monkeypatch):
    from plataforma import app as api
    from pricing import servicio
    def falta(_): raise FileNotFoundError('modelo.cbm')
    monkeypatch.setattr(servicio,'simular_configurado',falta)
    api.almacen.fecha_simulada = CORTE
    assert TestClient(api.app).post('/pricing/simular',json=solicitud().model_dump(mode='json')).status_code == 503
