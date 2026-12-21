"""Un CatBoost global para todos los SKU; validación temporal y artefactos auditables."""
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path

import catboost
from catboost import CatBoostRegressor
import numpy as np
import pandas as pd

from pricing.datos import CATEGORICAS, FEATURES, VERSION, DatosInsuficientes, contexto_futuro, precio_vigente

PARAMETROS = dict(loss_function='Poisson', eval_metric='Poisson', learning_rate=.06, random_seed=7,
    thread_count=4, cat_features=CATEGORICAS, monotone_constraints={'precio_indice':-1},
    max_ctr_complexity=1, has_time=True, allow_writing_files=False, verbose=False)


def _metricas(real, predicha):
    real = np.asarray(real, dtype=float); predicha = np.asarray(predicha, dtype=float)
    total = real.sum()
    return {'wape':float(np.abs(real-predicha).sum()/total) if total else None,
            'sesgo_pct':float(100*(predicha.sum()/total-1)) if total else None}


class ModeloDemanda:
    def __init__(self, modelo, metadata):
        self.modelo = modelo
        self.metadata = metadata

    def predecir(self, features):
        pred = np.asarray(self.modelo.predict(features[FEATURES], prediction_type='Exponent'), dtype=float)
        if not np.isfinite(pred).all():
            raise DatosInsuficientes('El modelo produjo una demanda no finita')
        return np.maximum(0, pred)

    def guardar(self, carpeta: Path):
        carpeta.mkdir(parents=True, exist_ok=True)
        modelo = carpeta/'modelo.cbm'
        self.modelo.save_model(str(modelo))
        self.metadata['modelo_sha256'] = hashlib.sha256(modelo.read_bytes()).hexdigest()
        (carpeta/'metadata.json').write_text(json.dumps(self.metadata,ensure_ascii=False,indent=2)+'\n', encoding='utf-8')

    @classmethod
    def cargar(cls, carpeta: Path):
        meta = json.loads((carpeta/'metadata.json').read_text(encoding='utf-8'))
        if meta['version_features'] != VERSION or meta['features'] != FEATURES:
            raise DatosInsuficientes('Esquema de modelo incompatible; vuelva a entrenar')
        ruta = carpeta/'modelo.cbm'
        if hashlib.sha256(ruta.read_bytes()).hexdigest() != meta['modelo_sha256']:
            raise DatosInsuficientes('El modelo no coincide con su manifiesto')
        modelo = CatBoostRegressor()
        modelo.load_model(str(ruta))
        return cls(modelo, meta)

    @classmethod
    def para_corte(cls, raiz: Path, corte: date):
        """`raiz` es un artefacto o una carpeta de artefactos: elige el más reciente entrenado hasta el corte."""
        if (raiz/'metadata.json').exists():
            return cls.cargar(raiz)
        candidatos = []
        for meta in raiz.glob('*/metadata.json'):
            hasta = date.fromisoformat(json.loads(meta.read_text(encoding='utf-8'))['entrenado_hasta'])
            if hasta <= corte:
                candidatos.append((hasta, meta.parent))
        if not candidatos:
            raise FileNotFoundError(f'No hay modelo de pricing entrenado hasta {corte} en {raiz}')
        return cls.cargar(max(candidatos)[1])


def evaluar_horizonte(modelo, panel, origen, horizonte):
    """Pronóstico congelado desde `origen`, igual que en la simulación, contra lo vendido después.

    Solo se comparan días-bodega con stock: un quiebre no cuenta como error del modelo.
    """
    fin = pd.Timestamp(origen)+pd.Timedelta(days=horizonte)
    futuro = panel[(panel.fecha > pd.Timestamp(origen)) & (panel.fecha <= fin)]
    filas, omitidos = [], 0
    for sku in sorted(panel.sku.unique()):
        try:
            base = contexto_futuro(panel, sku, origen, horizonte, precio_vigente(panel, sku, origen)['precio_neto'])
        except DatosInsuficientes:
            omitidos += 1
            continue
        base['predicha'] = modelo.predecir(base)
        m = base[['bodega_id','fecha','predicha','media_28d']].merge(
            futuro.loc[futuro.sku == sku, ['bodega_id','fecha','cantidad','censurado_stock']],
            on=['bodega_id','fecha'], validate='one_to_one')
        m = m[~m.censurado_stock]
        filas.append({'sku':sku, 'real':float(m.cantidad.sum()), 'modelo':float(m.predicha.sum()),
                      'baseline':float(m.media_28d.sum())})
    if not filas:
        raise DatosInsuficientes('Ningún SKU tiene historia suficiente para evaluar el horizonte')
    t = pd.DataFrame(filas)
    error = (t.modelo-t.real).abs()/t.real.where(t.real > 0)
    return {'tipo':'pronostico_congelado_por_sku', 'origen':str(origen), 'fin':str(fin.date()),
            'horizonte_dias':horizonte, 'sku_evaluados':len(t), 'sku_omitidos':omitidos,
            'modelo':_metricas(t.real, t.modelo), 'baseline_media_28d':_metricas(t.real, t.baseline),
            'alcance':'Mide el nivel de demanda a precio observado con el contexto congelado del origen; '
                      'no valida la respuesta a precios nunca observados.'}, dict(zip(t.sku, error))


def entrenar(datos, panel, *, iteraciones=300, profundidad=6, horizonte=28):
    filas = panel.loc[panel.entrenable].sort_values(['fecha','sku','bodega_id'])
    if filas.empty or filas.sku.nunique() < 2:
        raise DatosInsuficientes('El entrenamiento global requiere al menos dos SKU con historial')
    origen = datos.corte-timedelta(days=horizonte)
    inicio_validacion = pd.Timestamp(origen)-pd.Timedelta(days=horizonte-1)
    train = filas[filas.fecha < inicio_validacion]
    validacion = filas[(filas.fecha >= inicio_validacion) & (filas.fecha <= pd.Timestamp(origen))]
    if train.fecha.nunique() < 28 or validacion.fecha.nunique() < 14:
        raise DatosInsuficientes('Se requiere historia para entrenamiento, validación y un horizonte de prueba')
    if train.cantidad.nunique() < 2:
        raise DatosInsuficientes('La demanda de entrenamiento es constante; no hay variación para aprender una curva')
    parametros = {**PARAMETROS, 'iterations':iteraciones, 'depth':profundidad}
    seleccion = CatBoostRegressor(**parametros)
    seleccion.fit(train[FEATURES], train.cantidad, eval_set=(validacion[FEATURES], validacion.cantidad),
                  early_stopping_rounds=40)
    evaluacion, error_sku = evaluar_horizonte(ModeloDemanda(seleccion, {}), panel, origen, horizonte)
    evaluacion.update({'inicio_validacion':str(inicio_validacion.date()), 'filas_train':len(train),
                       'filas_validacion':len(validacion)})
    mejor = max(1, seleccion.tree_count_)
    modelo = CatBoostRegressor(**{**parametros,'iterations':mejor})
    modelo.fit(filas[FEATURES], filas.cantidad)
    soporte = {}
    for sku, g in filas.groupby('sku'):
        ventas = g[g.cantidad > 0]
        if ventas.empty:
            continue
        q = g.precio_indice.quantile([.05,.5,.95])
        soporte[sku] = {'dias_con_venta':int(ventas.fecha.nunique()), 'filas_observables':len(g),
            'niveles_lista':int(g.lista_vigente.round(2).nunique()),
            'precio_indice_p05':float(q.loc[.05]), 'precio_indice_p95':float(q.loc[.95]),
            'variacion_precio_pct':float((q.loc[.95]-q.loc[.05])/q.loc[.5]*100),
            'error_horizonte_pct':None if pd.isna(error_sku.get(sku)) else float(100*error_sku[sku])}
    metadata = {'modelo_id':f'catboost-global-{datos.corte}-{datos.huella[:12]}',
        'algoritmo':'CatBoostRegressor global Poisson, monótono decreciente en precio_indice',
        'catboost_version':catboost.__version__,
        'version_features':VERSION, 'features':FEATURES, 'categoricas':CATEGORICAS,
        'entrenado_hasta':str(datos.corte),'datos_sha256':datos.huella,
        'iteraciones':mejor,'sku_entrenados':int(filas.sku.nunique()),'filas_panel':len(panel),
        'filas_entrenamiento_final':len(filas), 'filas_censuradas_stock':int(panel.censurado_stock.sum()),
        'evaluacion':evaluacion, 'soporte_por_sku':soporte,
        'importancia_features':dict(zip(FEATURES,map(float,modelo.feature_importances_))),
        'limitaciones':['Demanda medida por unidades de pedidos no cancelados, no demanda perdida observada.',
            'Bodega inferida por ciudad; no existe bodega por pedido. Cancelación y atributos de catálogo son foto final.',
            'Precios observacionales: la lista cambia una vez y los descuentos siguen la mezcla de clientes; '
            'no hay experimentos de precio, así que la elasticidad no está identificada causalmente.',
            'Los árboles no extrapolan: fuera del rango de precios observado la curva del modelo es plana '
            'y el optimizador la prolonga con una elasticidad explícita.',
            'Días con quiebre o inventario desconocido se excluyen del entrenamiento y de los promedios de demanda.']}
    return ModeloDemanda(modelo,metadata)
