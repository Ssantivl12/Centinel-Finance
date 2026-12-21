"""Unidad de trabajo serializable para el volumen del kit.

La instantánea es durable y protegida por un advisory lock transaccional entre procesos.
La bitácora adicional es append-only para el rol runtime. Los checkpoints usan su propio
esquema. Migrar a tablas por agregado cuando el volumen exija concurrencia por cliente.

La base puede estar a cientos de milisegundos: cada transacción reutiliza la conexión del proceso y
hace un número fijo de idas y vueltas, sin importar cuántos eventos tenga la bitácora.
"""
import json
from contextlib import contextmanager

import psycopg
from psycopg.types.json import Jsonb

OPCIONES = {'connect_timeout': 5, 'options': '-c lock_timeout=15s',
            'keepalives': 1, 'keepalives_idle': 30, 'keepalives_interval': 10, 'keepalives_count': 3}


class RepositorioPostgres:
    def __init__(self,url):
        self.url=url
        self._conexion=None

    def _leer(self,conocida):
        if self._conexion is None or self._conexion.closed:
            self._conexion=psycopg.connect(self.url,**OPCIONES)
        c=self._conexion
        with c.pipeline():
            c.execute('SELECT pg_advisory_xact_lock(78345192)')
            cur=c.execute('SELECT actualizado_en, CASE WHEN actualizado_en IS DISTINCT FROM %s::timestamptz '
                          'THEN contenido END FROM centinela_app.estado WHERE id=1',(conocida,))
        return cur.fetchone() or (None,None)

    @contextmanager
    def unidad(self,conocida=None):
        """Entrega (conexión, contenido, versión). El contenido es None sin estado guardado (versión None) o
        cuando la versión guardada es `conocida`: quien la conoce ya tiene ese estado en memoria.
        Las transacciones de un proceso son secuenciales (las serializa el candado del Almacen)."""
        try:
            try:
                version,contenido=self._leer(conocida)
            except psycopg.OperationalError:
                if not self._caida(): raise
                self._conexion=None
                version,contenido=self._leer(conocida)
            c=self._conexion
            yield c, contenido, version
            c.commit()
        except BaseException:
            self._revertir()
            raise

    def _caida(self):
        return self._conexion is None or self._conexion.closed or self._conexion.broken

    def _revertir(self):
        try:
            if not self._caida(): self._conexion.rollback()
        except psycopg.Error:
            pass
        if self._caida() or self._conexion.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
            self.cerrar()

    def cerrar(self):
        if self._conexion is not None:
            self._conexion.close()
        self._conexion=None

    def guardar(self,c,contenido,eventos):
        """Escribe el estado y la auditoría nueva; devuelve la versión escrita."""
        with c.pipeline():
            estado=c.execute('INSERT INTO centinela_app.estado(id,contenido,actualizado_en) VALUES(1,%s,clock_timestamp()) '
                             'ON CONFLICT(id) DO UPDATE SET contenido=excluded.contenido,actualizado_en=excluded.actualizado_en '
                             'RETURNING actualizado_en',(Jsonb(contenido),))
            cur=c.execute('SELECT secuencia,huella FROM centinela_app.auditoria WHERE secuencia=ANY(%s)',
                          ([e.secuencia for e in eventos],))
        version=estado.fetchone()[0]
        existentes=dict(cur.fetchall())
        if any(existentes.get(e.secuencia,e.huella)!=e.huella for e in eventos):
            raise ValueError('Intento de modificar auditoría persistida')
        nuevos=[(e.secuencia,Jsonb(e.model_dump(mode='json')),e.huella) for e in eventos if e.secuencia not in existentes]
        if nuevos:
            with c.cursor() as cur:
                cur.executemany('INSERT INTO centinela_app.auditoria VALUES(%s,%s,%s)',nuevos)
        return version


def serializable(valor):
    return json.loads(json.dumps(valor,default=lambda x:x.model_dump(mode='json') if hasattr(x,'model_dump') else str(x)))
