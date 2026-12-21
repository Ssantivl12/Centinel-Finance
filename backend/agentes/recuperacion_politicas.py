"""Recuperación opcional una vez por análisis; conserva todas las reglas obligatorias."""
import os

from agentes.errores import FalloAgente
from conocimiento.embeddings import VectorizacionNoDisponible
from conocimiento.vectorial import IndiceNoDisponible, buscar_configurado


def recuperar(alerta, politicas):
    modo = os.getenv('POLITICAS_BUSQUEDA', 'catalogo')
    if modo == 'catalogo':
        return politicas, None
    if modo != 'pgvector':
        raise FalloAgente('configuracion_politicas_invalida', 'POLITICAS_BUSQUEDA debe ser catalogo o pgvector')
    from agentes.escenarios import ESCENARIOS
    modulo = ESCENARIOS[alerta.tipo].modulo_politicas
    try:
        resultado = buscar_configurado(modulo=modulo, corte=alerta.fecha_simulada,
                                       consulta=alerta.titulo[:2000], limite=8)
    except (IndiceNoDisponible, VectorizacionNoDisponible, OSError) as exc:
        raise FalloAgente('politicas_vectoriales_no_disponibles', str(exc)) from exc
    conocidas = {(p.chunk_id, int(p.version)): p for p in politicas}
    relevantes = []
    for coincidencia in resultado.resultados:
        f = coincidencia.fragmento
        p = conocidas.get((f.id, f.version))
        if p is None or p.huella != f.huella:
            raise FalloAgente('politicas_desactualizadas', 'El catálogo cambió durante la ejecución; reinicie la API')
        relevantes.append(p)
    seleccionadas = {p.chunk_id for p in relevantes}
    ordenadas = (*relevantes, *(p for p in politicas if p.chunk_id not in seleccionadas))
    traza = {'perfil': resultado.perfil, 'catalogo_sha256': resultado.catalogo_sha256,
             'fragmentos': [{'chunk_id': c.fragmento.id, 'similitud': c.similitud} for c in resultado.resultados]}
    return ordenadas, traza
