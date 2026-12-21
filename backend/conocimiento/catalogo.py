"""Carga validada de JSONL, selección por dominio y vigencia, sin servicios externos."""
import hashlib
import json
import os
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

Modulo = Literal['mora', 'descuentos', 'inventario', 'pricing', 'churn']
MODULOS = ('mora', 'descuentos', 'inventario', 'pricing', 'churn')
DIRECTORIO_DEFAULT = Path(__file__).resolve().parents[2] / 'knowledge' / 'Vectorizable'
FUENTES = {
    'FIN-POL-004': 'Politica_Credito_y_Cartera.pdf',
    'COM-POL-002': 'Politica_Descuentos_Comerciales.pdf',
    'OPE-POL-007': 'Politica_Inventario_y_Precios.pdf',
}


class PoliticaInvalida(ValueError):
    """No se puede usar un catálogo incompleto, ambiguo o fuera de vigencia."""


class FragmentoPolitica(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True, str_strip_whitespace=True)

    id: str = Field(min_length=1)
    documento: str = Field(min_length=1)
    codigo: Literal['FIN-POL-004', 'COM-POL-002', 'OPE-POL-007']
    version: int = Field(gt=0, strict=True)
    vigente_desde: date
    aprobado_por: str = Field(min_length=1)
    seccion: str = Field(min_length=1)
    tipo: Literal['objetivo', 'regla', 'control', 'procedimiento', 'alerta', 'prohibicion', 'formula']
    contenido: str = Field(min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)
    fuente: str = Field(min_length=1)
    pagina: int = Field(gt=0, strict=True)

    @model_validator(mode='after')
    def validar_identidad_y_reglas(self):
        if not self.id.startswith(self.codigo + '-'):
            raise ValueError('El id debe comenzar por el código de la política')
        if self.fuente.replace('(1)', '') != FUENTES[self.codigo]:
            raise ValueError('La fuente no corresponde a la política')
        m = self.metadata
        json.dumps(m, allow_nan=False)
        if self.id in ('OPE-POL-007-COB-A', 'OPE-POL-007-COB-B', 'OPE-POL-007-COB-C'):
            if m.get('clase') != self.id[-1] or type(m.get('cobertura_minima_dias')) is not int or m['cobertura_minima_dias'] <= 0:
                raise ValueError('Cobertura ABC inválida o incompleta')
        if self.id.startswith('OPE-POL-007-MARGEN-'):
            if not isinstance(m.get('linea'), str) or not m['linea'].strip():
                raise ValueError('Falta la línea del margen mínimo')
            self._porcentaje('margen_minimo_pct')
        if 'aumento_costo_pct_mayor_a' in m or 'plazo_revision_dias_habiles' in m:
            self._porcentaje('aumento_costo_pct_mayor_a')
            if type(m.get('plazo_revision_dias_habiles')) is not int or m['plazo_revision_dias_habiles'] <= 0:
                raise ValueError('El plazo de revisión de precios debe ser un entero positivo de días hábiles')
        if self.id.startswith('COM-POL-002-TOPE-'):
            if not isinstance(m.get('segmento'), str) or not m['segmento'].strip():
                raise ValueError('Falta el segmento del tope')
            self._porcentaje('tope_sin_aprobacion_pct')
            self._porcentaje('tope_con_aprobacion_pct')
            if m['tope_sin_aprobacion_pct'] > m['tope_con_aprobacion_pct']:
                raise ValueError('El tope especial no puede ser menor al ordinario')
        return self

    def _porcentaje(self, campo):
        valor = self.metadata.get(campo)
        if type(valor) not in (int, float) or not 0 <= valor < 100:
            raise ValueError(f'{campo} debe estar entre 0 y 100 (exclusivo)')

    @computed_field
    @property
    def modulos(self) -> list[Modulo]:
        if self.codigo == 'FIN-POL-004':
            return ['mora', 'churn']
        if self.codigo == 'COM-POL-002':
            return ['descuentos', 'pricing', 'churn']
        if self.seccion == 'Objetivo':
            return ['inventario', 'pricing', 'churn']
        if self.seccion == 'Revisión de precios':
            return ['pricing', 'churn']
        return ['inventario', 'churn']

    @computed_field
    @property
    def fuente_ruta(self) -> str:
        return f'knowledge/Originals/{FUENTES[self.codigo]}'

    @computed_field
    @property
    def huella(self) -> str:
        original = {k: getattr(self, k) for k in type(self).model_fields}
        serializado = json.dumps(original, ensure_ascii=False, sort_keys=True, default=str, allow_nan=False)
        return hashlib.sha256(serializado.encode('utf-8')).hexdigest()

    @computed_field
    @property
    def texto_embedding(self) -> str:
        return f'{self.seccion}\n{self.contenido}'


def cargar_catalogo(directorio: Path | str | None = None) -> tuple[FragmentoPolitica, ...]:
    raiz = Path(directorio or os.getenv('POLITICAS_DIR') or DIRECTORIO_DEFAULT)
    archivos = sorted(p for p in raiz.glob('*.jsonl') if p.name != 'politicas_combinadas.jsonl')
    if not archivos:
        raise FileNotFoundError(f'No hay políticas JSONL en {raiz}. Configure POLITICAS_DIR.')
    fragmentos = {}
    documentos = {}
    for archivo in archivos:
        for numero, linea in enumerate(archivo.read_text(encoding='utf-8-sig').splitlines(), 1):
            if not linea.strip():
                continue
            try:
                f = FragmentoPolitica.model_validate_json(linea)
                clave = (f.id, f.version)
                if clave in fragmentos and fragmentos[clave] != f:
                    raise ValueError(f'Fragmento duplicado contradictorio: {f.id} v{f.version}')
                doc = (f.codigo, f.version)
                firma = (f.documento, f.vigente_desde, f.aprobado_por, f.fuente_ruta)
                if doc in documentos and documentos[doc] != firma:
                    raise ValueError(f'Metadatos de documento inconsistentes: {f.codigo} v{f.version}')
                documentos[doc] = firma
                fragmentos[clave] = f
            except ValueError as exc:
                raise PoliticaInvalida(f'{archivo.name}:{numero}: {exc}') from exc
    faltantes = set(FUENTES) - {f.codigo for f in fragmentos.values()}
    if faltantes:
        raise PoliticaInvalida(f'Faltan documentos: {", ".join(sorted(faltantes))}')
    for codigo in FUENTES:
        versiones = sorted((v, firma[1]) for (c, v), firma in documentos.items() if c == codigo)
        if any(b[1] < a[1] for a, b in zip(versiones, versiones[1:])):
            raise PoliticaInvalida(f'Versiones con vigencia fuera de orden: {codigo}')
    return tuple(fragmentos.values())


def seleccionar(fragmentos: tuple[FragmentoPolitica, ...], modulo: Modulo, corte: date) -> tuple[FragmentoPolitica, ...]:
    if modulo not in MODULOS:
        raise ValueError(f'Módulo desconocido: {modulo}')
    versiones = {}
    for f in fragmentos:
        if f.vigente_desde <= corte:
            versiones[f.codigo] = max(versiones.get(f.codigo, 0), f.version)
    return tuple(f for f in fragmentos if versiones.get(f.codigo) == f.version and modulo in f.modulos)


def politicas_para(modulo: Modulo, corte: date) -> tuple[FragmentoPolitica, ...]:
    return seleccionar(cargar_catalogo(), modulo, corte)


def coberturas(corte: date) -> dict[str, int]:
    filas = [f for f in politicas_para('inventario', corte) if 'cobertura_minima_dias' in f.metadata]
    resultado = {f.metadata['clase']: f.metadata['cobertura_minima_dias'] for f in filas}
    if len(filas) != 3 or set(resultado) != {'A', 'B', 'C'}:
        raise PoliticaInvalida(f'Falta una política de cobertura ABC completa vigente al {corte}')
    return resultado


def margen_minimo(linea: str, corte: date) -> float:
    filas = [f for f in politicas_para('pricing', corte)
             if f.codigo == 'OPE-POL-007' and f.metadata.get('linea') == linea and 'margen_minimo_pct' in f.metadata]
    if len(filas) != 1:
        raise PoliticaInvalida(f'Falta un margen mínimo único vigente para {linea} al {corte}')
    return float(filas[0].metadata['margen_minimo_pct'])


def revision_precios(corte: date) -> FragmentoPolitica | None:
    """Regla de OPE-POL-007 que exige revisar el precio tras un alza de costo; None antes de su vigencia."""
    vigentes = politicas_para('pricing', corte)
    if not vigentes:
        return None
    filas = [f for f in vigentes if f.codigo == 'OPE-POL-007' and 'aumento_costo_pct_mayor_a' in f.metadata]
    if len(filas) != 1:
        raise PoliticaInvalida(f'Falta una regla única de revisión de precios vigente al {corte}')
    return filas[0]


def topes_descuento(segmento: str, corte: date) -> dict[str, Any]:
    filas = [f for f in politicas_para('descuentos', corte) if f.metadata.get('segmento') == segmento]
    if len(filas) != 1:
        raise PoliticaInvalida(f'Falta un tope de descuento único vigente para {segmento} al {corte}')
    return dict(filas[0].metadata)
