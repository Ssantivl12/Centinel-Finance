"""Pruebas de comportamiento, independencia de dominios y aprobación versionada."""
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentes.investigacion import EvidenciaCliente
from agentes.orquestador import Orquestador
from agentes.retencion import validar_oferta
from contratos.alerta import EstadoAlerta
from datos.clientes import Snapshot, cargar_csv
from plataforma import app as api
from plataforma.almacen import Almacen
from tests.falsos import ClaudeFalso
from vigia.clientes import barrer, detectar, relacionar


@pytest.fixture
def snapshot():
    inicio=date(2026,1,1)
    pedidos=[{'pedido_id':f'P{i}','cliente_id':'C1','fecha':inicio+timedelta(days=i*7),
              'estado':'Facturado','vendedor_id':'V1','ciudad':'Bogotá'} for i in range(16)]
    lineas=[{**p,'sku':'S1','linea':'Hogar','clase_abc':'A','cantidad':10,'precio_unitario':100,
             'costo_unitario':50,'valor_neto':1000,'descuento_pct':0,'aprobacion_especial':'N'} for p in pedidos]
    cliente={'cliente_id':'C1','fecha_alta':date(2025,1,1),'segmento':'Mayoristas','vendedor_id':'V1',
             'ciudad':'Bogotá','plazo_dias':45,'cupo_credito':10000}
    return Snapshot(date(2026,6,1),pedidos,lineas,[cliente])


def test_cadencia_dedup_y_mora_independientes(snapshot):
    almacen=Almacen(); mora=almacen.alertas['A-0001'].model_copy(deep=True)
    mora.entidad.entidad_id='C1'; mora.fecha_simulada=snapshot.corte; almacen.alertas={mora.alert_id:mora}
    ids=barrer(almacen,snapshot)
    assert len(ids)==1 and barrer(almacen,snapshot)==[]
    alerta=almacen.alertas[ids[0]]
    assert alerta.tipo=='cliente_en_fuga' and alerta.relacionadas==['A-0001']
    assert mora.tipo=='mora_creciente' and mora.estado==EstadoAlerta.nueva
    assert alerta.confianza.valor is None
    assert alerta.impacto.horizonte_dias==30


def test_futuro_no_cambia_features_ni_resultados(snapshot):
    futuro={**snapshot.pedidos[-1],'pedido_id':'FUT','fecha':snapshot.corte+timedelta(days=1)}
    otro=Snapshot(snapshot.corte,[*snapshot.pedidos,futuro],snapshot.lineas,list(snapshot.clientes.values()))
    assert snapshot.actividad('C1')==otro.actividad('C1')
    assert snapshot.version==otro.version


def test_compras_mismo_dia_cuentan_en_regla_oficial(snapshot):
    otros=[{**p, 'pedido_id':p['pedido_id']+'-otro'} for p in snapshot.pedidos]
    s=Snapshot(snapshot.corte,[*snapshot.pedidos,*otros],snapshot.lineas,list(snapshot.clientes.values()))
    assert s.actividad('C1')['intervalo_prom_dias']==round(105/31,4)
    assert s.actividad('C1')['intervalo_dias_distintos']==7


def test_recompra_cierra_solo_episodio_comercial(snapshot):
    a=Almacen(); a.alertas={}; ident=barrer(a,snapshot)[0]
    recompra={**snapshot.pedidos[-1],'pedido_id':'NEW','fecha':snapshot.corte}
    s=Snapshot(snapshot.corte,[*snapshot.pedidos,recompra],snapshot.lineas,list(snapshot.clientes.values()))
    barrer(a,s)
    assert a.alertas[ident].cerrada_por_recompra


@pytest.mark.parametrize('cambios',[
    {'descuento':16}, {'dias_mora':61}, {'dias_mora':31}, {'supera_cupo':True},
    {'cantidad':11}, {'costo':90}, {'existencia':None}, {'descuento':-1},
])
def test_oferta_no_puede_evitar_politicas(cambios):
    base=dict(segmento='Mayoristas',linea='Hogar',cantidad=10,precio=100,costo=50,descuento=15,existencia=10)
    with pytest.raises(ValueError): validar_oferta(**{**base,**cambios})


def test_frontera_de_margen_y_contado():
    r=validar_oferta(segmento='Mayoristas',linea='Hogar',cantidad=10,precio=100,costo=63.75,
                     descuento=15,existencia=10,dias_mora=31,contado=True)
    assert r['margen_pct']==25 and r['beneficio_recuperacion_cop'] is None


def preparar_flujo(monkeypatch,snapshot,planes=None):
    almacen=Almacen(ejemplos=False); almacen.fecha_simulada=snapshot.corte
    ident=barrer(almacen,snapshot)[0]; q=snapshot.consulta('actividad_cliente','C1')
    fake=ClaudeFalso({'PlanInvestigacion':[{'herramientas':['contexto_cartera','productos_habituales'],
        'hipotesis':'Verificar restricciones sin asumir causalidad','terminar':True}],
        'AnalisisLLM':[{'que_paso':'Se interrumpió la actividad comercial.',
            'causa':{'texto':'El motivo todavía se desconoce.','estado':'desconocida','confianza':'baja','query_ids':[q.query_id]},
            'afirmaciones':[{'texto':'Hay inactividad frente al patrón habitual.','valores':[],'query_id':q.query_id}],
            'riesgos_y_supuestos':['No hay información del contacto comercial.'],
            'evidencia_faltante':['Respuesta del cliente al contacto diagnóstico.']}],
        'RedaccionEstratega':[{'accion_recomendada':'contacto_diagnostico','resumen':'Solicitar contacto diagnóstico.',
                              'riesgos':['El motivo no se conoce.'], 'planes':planes or []}],
        'RespuestaDecisor':[{'accion_id':'plan_1' if planes else 'contacto_diagnostico','probabilidad_accion':.8,'cumple_politica':True,
            'probabilidad_cumple':.9,'evidencia_suficiente':True,'probabilidad_evidencia':.8,
            'urgencia':'media','extractos_con_instrucciones':[]}]})
    fuente=lambda corte:snapshot
    orq=Orquestador(fake,almacen,EvidenciaCliente(fuente))
    monkeypatch.setattr(api,'almacen',almacen); monkeypatch.setattr(api,'fuente',fuente); monkeypatch.setattr(api,'orquestador',orq)
    cliente=TestClient(api.app)
    assert cliente.post(f'/alertas/{ident}/analizar').status_code==202
    assert almacen.alertas[ident].estado=='propuesta', [e.model_dump() for e in almacen.bitacora]
    return almacen,cliente,ident


def test_flujo_editar_reaprobar_y_seguir_sin_atribuir(monkeypatch,snapshot):
    almacen,cliente,ident=preparar_flujo(monkeypatch,snapshot)
    paquete=almacen.paquetes[ident]
    assert paquete.causa.estado=='desconocida'
    assert all(a.impacto_esperado.monto_cop is None for a in paquete.alternativas)
    base={'accion_id':'contacto_diagnostico','usuario':'comercial.demo','rol':'comercial','version_paquete':1}
    assert cliente.post(f'/alertas/{ident}/decision',json={**base,'decision':'editar',
        'parametros':{'cliente_id':'C1','nota':'Priorizar contacto telefónico','plazo_dias':3}}).status_code==200
    assert almacen.alertas[ident].estado=='propuesta' and not almacen.sandbox
    assert almacen.paquetes[ident].version_paquete==2
    assert cliente.post(f'/alertas/{ident}/decision',json={**base,'decision':'aprobar'}).status_code==409
    assert cliente.post(f'/alertas/{ident}/decision',json={**base,'version_paquete':2,'decision':'aprobar'}).status_code==200
    assert almacen.alertas[ident].estado=='ejecutada'
    artefactos=next(iter(almacen.sandbox.values()))['artefactos']
    assert len(artefactos)==2 and artefactos[1]['depende_de']==[artefactos[0]['paso_id']]
    assert artefactos[0]['nota']=='Priorizar contacto telefónico'
    assert cliente.post(f'/alertas/{ident}/seguimientos',json={'fecha':str(snapshot.corte),'tipo':'contacto',
        'nota':'El vendedor debe confirmar el motivo.','usuario':'comercial.demo'}).status_code==201
    r=cliente.get(f'/alertas/{ident}/seguimientos').json()
    assert len(r['registros'])==1 and 'resultados' not in r
    assert cliente.get(f'/alertas/{ident}').json()['verificaciones']==[]
    assert almacen.bitacora_integra()


def test_rol_y_contexto_obsoleto_impiden_aprobar(monkeypatch,snapshot):
    almacen,cliente,ident=preparar_flujo(monkeypatch,snapshot)
    base={'accion_id':'contacto_diagnostico','usuario':'demo','rol':'compras','version_paquete':1,'decision':'aprobar'}
    assert cliente.post(f'/alertas/{ident}/decision',json=base).status_code==409
    almacen.fecha_simulada+=timedelta(days=1)
    assert cliente.post(f'/alertas/{ident}/decision',json={**base,'rol':'gerencia'}).status_code==409
    assert not almacen.sandbox


def test_kit_oficial_sin_volcar_csv():
    raiz=Path(__file__).resolve().parents[2]
    kit=next(iter(sorted(raiz.glob('Kit_Equipos-*/Kit_Equipos'))),raiz/'data/Kit_Equipos')
    if not kit.exists(): pytest.skip('Kit local no disponible')
    s=cargar_csv(kit,date(2026,9,30)); alertas=list(detectar(s))
    assert [a.entidad.entidad_id for a in alertas if a.bandeja=='bandeja']==['C0061']
    assert s.actividad('C0061')['dias_sin_comprar']==83
    assert s.cartera('C0061')['saldo_vencido_cop']==0
    assert s.exposicion('C0061')['exposicion_30d_cop']==29_469_987
    assert all(p.get('canal') for p in s.pedidos)
    assert all(r.get('proveedor_id') for r in s.lineas)
