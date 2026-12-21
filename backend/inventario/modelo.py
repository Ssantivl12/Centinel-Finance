"""LightGBM global directo multihorizonte, backtest temporal con purga de etiquetas."""
import hashlib
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from inventario.features import CATEGORICAS, FEATURES, VERSION, dataset, filas_origen, periodos

PARAMETROS = dict(objective='regression_l1', learning_rate=.05, num_leaves=15,
    min_data_in_leaf=30, feature_fraction=1., bagging_fraction=1., lambda_l2=1.,
    verbosity=-1, seed=42, deterministic=True, force_col_wise=True, num_threads=2)


def metricas(real, estimado):
    real, estimado = np.asarray(real, dtype=float), np.asarray(estimado, dtype=float)
    error = estimado - real
    denominador = np.abs(real).sum()
    smape = np.divide(2 * np.abs(error), np.abs(real) + np.abs(estimado),
                      out=np.zeros_like(error), where=(np.abs(real) + np.abs(estimado)) > 0)
    return {'n': len(real), 'mae': float(np.abs(error).mean()),
        'rmse': float(np.sqrt(np.square(error).mean())),
        'wape_pct': float(100 * np.abs(error).sum() / denominador) if denominador else None,
        'smape_pct': float(100 * smape.mean()), 'sesgo_unidades': float(error.mean()),
        'sesgo_pct': float(100 * error.sum() / denominador) if denominador else None}


class ModeloDemanda:
    def __init__(self, booster, categorias, metadata):
        self.booster, self.categorias, self.metadata = booster, categorias, metadata

    @staticmethod
    def matriz(filas, categorias):
        x = filas[FEATURES].copy()
        for c in CATEGORICAS:
            x[c] = pd.Categorical(x[c], categories=categorias[c]).codes.astype('int32')
        return x

    @classmethod
    def ajustar(cls, filas, iteraciones=160):
        categorias = {c: sorted(filas[c].unique().tolist()) for c in CATEGORICAS}
        matriz = cls.matriz(filas, categorias)
        train = lgb.Dataset(matriz, label=filas.objetivo_diario, categorical_feature=CATEGORICAS)
        booster = lgb.train(PARAMETROS, train, num_boost_round=iteraciones)
        return cls(booster, categorias, {})

    def estimar(self, filas):
        valores = np.maximum(0., self.booster.predict(self.matriz(filas, self.categorias), num_threads=2))
        pocos = filas.dias_historia.to_numpy() < 90
        valores[pocos] = (filas.demanda_30d / filas.dias_historia.clip(upper=30)).to_numpy()[pocos]
        if not np.isfinite(valores).all():
            raise ValueError('El modelo produjo una predicción no finita')
        return valores * filas.dias_periodo.to_numpy()

    def pronosticar(self, datos, corte, meses):
        corte = pd.Timestamp(corte)
        if not 1 <= meses <= self.metadata['meses_maximos']:
            raise ValueError('Horizonte fuera de los meses entrenados')
        if datos.objetivo != self.metadata['objetivo']:
            raise ValueError('La fuente de demanda no coincide con la del modelo')
        if corte < pd.Timestamp(self.metadata['entrenado_hasta']):
            raise ValueError('El modelo contiene etiquetas posteriores al corte; entrene otro modelo para replay')
        frame = filas_origen(datos.diario, corte, meses)
        frame['demanda_pronosticada'] = self.estimar(frame)
        frame['metodo'] = np.where(frame.dias_historia < 90, 'baseline_historia_corta', 'lightgbm')
        return frame

    def guardar(self, destino):
        destino = Path(destino)
        destino.mkdir(parents=True, exist_ok=True)
        self.booster.save_model(str(destino / 'modelo.txt'))
        metadata = {**self.metadata, 'categorias': self.categorias, 'features': FEATURES,
                    'modelo_sha256': hashlib.sha256((destino / 'modelo.txt').read_bytes()).hexdigest()}
        (destino / 'metadata.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2,
                                                        allow_nan=False), encoding='utf-8')

    @classmethod
    def cargar(cls, ruta):
        ruta = Path(ruta)
        metadata = json.loads((ruta / 'metadata.json').read_text(encoding='utf-8'))
        if metadata['version'] != VERSION or metadata['features'] != FEATURES:
            raise ValueError('Artefacto incompatible: reentrene el modelo')
        if hashlib.sha256((ruta / 'modelo.txt').read_bytes()).hexdigest() != metadata['modelo_sha256']:
            raise ValueError('El modelo no coincide con la huella de sus metadatos')
        return cls(lgb.Booster(model_file=str(ruta / 'modelo.txt')), metadata['categorias'], metadata)


def entrenar(datos, meses=3, folds=3, iteraciones=160):
    if not 1 <= meses <= 6 or not 2 <= folds <= 6 or not 10 <= iteraciones <= 2000:
        raise ValueError('Use 1–6 meses, 2–6 cortes de validación y 10–2000 iteraciones')
    filas = dataset(datos.diario, meses)
    candidatos = sorted(o for o in filas.origen.unique()
        if pd.Timestamp(o).is_month_end and periodos(o, meses)[-1][2] <= datos.fin)
    evaluaciones, detalle_cortes = [], []
    for origen in candidatos:
        train = filas.loc[filas.fin <= origen]
        test = filas.loc[filas.origen == origen]
        if train.origen.nunique() < 3 or test.horizonte.nunique() != meses:
            continue
        detalle_cortes.append((pd.Timestamp(origen), train, test))
    if len(detalle_cortes) < folds:
        raise ValueError(f'Historia insuficiente para {folds} cortes completos de {meses} meses; '
                         f'disponibles: {len(detalle_cortes)}. Reduzca horizonte/cortes o aporte más historia.')
    informes = []
    for origen, train, test in detalle_cortes[-folds:]:
        modelo = ModeloDemanda.ajustar(train, iteraciones)
        test = test.copy()
        test['pronostico'] = modelo.estimar(test)
        test['baseline'] = test.demanda_30d / 30 * test.dias_periodo
        evaluaciones.append(test)
        informes.append({'origen': str(origen.date()), 'train_filas': len(train), 'test_filas': len(test),
            'ultima_etiqueta_train': str(train.fin.max().date()),
            'primer_dia_test': str(test.inicio.min().date()), 'ultimo_dia_test': str(test.fin.max().date()),
            'modelo': metricas(test.real, test.pronostico), 'baseline_30d': metricas(test.real, test.baseline)})
    evaluacion = pd.concat(evaluaciones, ignore_index=True)
    def desglosar(columnas):
        resultado = []
        for clave, grupo in evaluacion.groupby(columnas):
            clave = clave if isinstance(clave, tuple) else (clave,)
            resultado.append({**dict(zip(columnas, [int(x) if isinstance(x, np.integer) else x for x in clave])),
                'modelo': metricas(grupo.real, grupo.pronostico),
                'baseline_30d': metricas(grupo.real, grupo.baseline)})
        return resultado
    global_modelo = metricas(evaluacion.real, evaluacion.pronostico)
    global_base = metricas(evaluacion.real, evaluacion.baseline)
    reporte = {'metodo': 'walk_forward_con_purga_por_fin_etiqueta', 'unidad': 'unidades_por_periodo',
        'hiperparametros_fijos': True, 'cortes': informes, 'global': global_modelo,
        'baseline_30d': global_base, 'por_horizonte': desglosar(['horizonte']),
        'por_sku_bodega': desglosar(['sku', 'bodega_id']),
        'supera_baseline_mae': global_modelo['mae'] < global_base['mae']}
    modelo = ModeloDemanda.ajustar(filas, iteraciones)
    huella = hashlib.sha256(pd.util.hash_pandas_object(
        datos.diario.sort_values(['sku', 'bodega_id', 'fecha']), index=False).values.tobytes()).hexdigest()
    modelo.metadata = {'version': VERSION, 'algoritmo': 'LightGBM global directo',
        'lightgbm_version': lgb.__version__, 'objetivo': datos.objetivo, 'meses_maximos': meses,
        'entrenado_hasta': str(datos.fin.date()), 'inicio_datos': str(datos.diario.fecha.min().date()),
        'filas_entrenamiento': len(filas), 'datos_sha256': huella, 'parametros': PARAMETROS,
        'iteraciones': iteraciones, 'validacion': reporte,
        'limitaciones': [
            'ABC histórica reconstruida con ventas de 90 días; no se usa la ABC actual del catálogo en features.',
            'Pedidos mide demanda solicitada bruta: no se usan cancelaciones sin fecha del evento.'
            if datos.objetivo == 'pedidos' else 'Salidas mide demanda atendida; puede subestimar demanda en quiebres.',
            'Un año de historia no permite validar estacionalidad anual recurrente.',
            'Los cortes evalúan decisiones de pronóstico; horizontes de cortes sucesivos pueden solaparse.',
            'Proveedor, riesgo JEV, órdenes futuras y estados finales no son variables del modelo.']}
    return modelo, evaluacion
