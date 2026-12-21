"""Contraste independiente de reglas y semillas. Nunca pasa etiquetas al detector."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

from datos.clientes import cargar_csv, fecha, VERSION
from datos.descuentos import control_semanal
from vigia.clientes import detectar
from vigia.mora_snapshot import detectar as detectar_mora


def evaluar(kit, corte):
    s=cargar_csv(kit,corte)
    compras=defaultdict(list)
    for p in s.pedidos:
        if p['estado']!='Cancelado': compras[p['cliente_id']].append(fecha(p['fecha']))
    esperados=set(); insuficientes=[]
    for cid in s.clientes:
        ds=sorted(compras[cid])
        if len(ds)<10 or ds[0]==ds[-1]:
            insuficientes.append(cid)
        elif (corte-ds[-1]).days*(len(ds)-1)>3*(ds[-1]-ds[0]).days:
            esperados.add(cid)
    alertas=list(detectar(s)); mora=list(detectar_mora(s)); control=control_semanal(s)
    detectados={a.entidad.entidad_id for a in alertas if a.detector.detector_id=='cadencia_cliente'}
    return {'corte':str(corte),'formula_version':VERSION,'data_version':s.version,
        'regla_churn':{'esperados':sorted(esperados),'detectados':sorted(detectados),
            'faltantes':sorted(esperados-detectados),'adicionales':sorted(detectados-esperados),
            'historia_insuficiente':len(insuficientes),'coincide':esperados==detectados},
        'exploratorios_churn':[a.entidad.entidad_id for a in alertas if a.detector.detector_id=='deterioro_cliente'],
        'mora_detectados':[a.entidad.entidad_id for a in mora],
        'descuentos_no_pasan':[v['vendedor_id'] for v in control['vendedores'] if v['resultado']=='NO PASA'] if control else [],
        'precision_comercial':None,
        'interpretacion':'Coincidir con la fórmula acredita reglas. Encontrar una entidad sembrada acredita ese escenario sintético. Ninguno mide precisión comercial, recuperación ni causalidad.'}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--kit',type=Path,required=True)
    p.add_argument('--cortes',nargs='+',type=date.fromisoformat,default=[date(2026,6,30),date(2026,8,31),date(2026,9,30)])
    p.add_argument('--semillas',nargs='*',type=int,default=[])
    p.add_argument('--salida',type=Path,required=True)
    args=p.parse_args()
    informe={'origen':'kit oficial y generador local sin modificar','proveedores':'sin modelos',
             'oficial':[evaluar(args.kit,c) for c in args.cortes],'alternativos':[]}
    for semilla in args.semillas:
        with tempfile.TemporaryDirectory(prefix=f'centinela-semilla-{semilla}-') as temporal:
            raiz=Path(temporal); etiquetas=raiz/'etiquetas.json'
            entorno={**os.environ,'SEMILLA':str(semilla),'SALIDA':str(raiz/'datos/csv'),
                     'GUARDAR_ESCENARIOS':str(etiquetas)}
            subprocess.run([sys.executable,str(args.kit.resolve()/'generador/generar_dataset.py')],
                env=entorno,check=True,capture_output=True,text=True)
            evaluaciones=[evaluar(raiz,c) for c in args.cortes]
            sembrados=json.loads(etiquetas.read_text(encoding='utf-8'))
            for e in evaluaciones:
                e['escenarios_sembrados']={
                    'churn':{'entidad':sembrados['s5_cliente'],'detectado':sembrados['s5_cliente'] in e['regla_churn']['detectados']},
                    'mora':{'entidad':sembrados['s2_cliente'],'detectado':sembrados['s2_cliente'] in e['mora_detectados']},
                    'descuentos':{'entidad':sembrados['s4_vendedor'],'detectado':sembrados['s4_vendedor'] in e['descuentos_no_pasan']}}
            informe['alternativos'].append({'semilla':semilla,'evaluaciones':evaluaciones})
    args.salida.parent.mkdir(parents=True,exist_ok=True)
    args.salida.write_text(json.dumps(informe,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'Informe guardado en {args.salida}')
    todos=[*informe['oficial'],*(e for a in informe['alternativos'] for e in a['evaluaciones'])]
    return 0 if all(e['regla_churn']['coincide'] for e in todos) else 1


if __name__=='__main__':
    raise SystemExit(main())
