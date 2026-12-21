"""Comprobación semántica optativa con los pesos reales ya descargados; no usa red ni Postgres."""
import os
from datetime import date

import pytest

from conocimiento.catalogo import cargar_catalogo, seleccionar
from conocimiento.embeddings import ARTEFACTO_DEFAULT, PERFIL, ArtefactoEmbeddings, EmbeddingsLocales, huella_catalogo

pytestmark = pytest.mark.skipif(os.getenv('POLITICAS_PROBAR_MODELO_LOCAL') != '1',
                                reason='Prueba local optativa; requiere preparar-vectores')


@pytest.mark.parametrize('modulo,consulta,esperado', [
    ('mora', 'Qué hacer con un cliente con más de 60 días vencidos', 'FIN-POL-004-SEG-MAS-60'),
    ('descuentos', 'Tope de descuento permitido para Mayoristas', 'COM-POL-002-TOPE-MAYORISTAS'),
    ('inventario', 'Cobertura mínima de productos clase A', 'OPE-POL-007-COB-A'),
    ('pricing', 'Margen mínimo de la línea Hogar', 'OPE-POL-007-MARGEN-HOGAR'),
])
def test_fragmento_esperado_en_contexto_vectorial(modulo, consulta, esperado):
    artefacto = ArtefactoEmbeddings.cargar(ARTEFACTO_DEFAULT)
    assert artefacto.perfil == PERFIL and artefacto.catalogo_sha256 == huella_catalogo(cargar_catalogo())
    permitidos = {(f.id, f.version) for f in seleccionar(cargar_catalogo(), modulo, date(2026, 9, 30))}
    consulta_vector = EmbeddingsLocales().consulta(consulta)
    ranking = sorted(((sum(a*b for a, b in zip(consulta_vector, r.embedding)), r.fragmento.id)
                      for r in artefacto.registros if (r.fragmento.id, r.fragmento.version) in permitidos), reverse=True)
    assert esperado in [ident for _, ident in ranking[:8]]
