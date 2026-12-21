"""Métricas compartidas al corte; el dominio de cartera no crea alertas comerciales.

El adaptador CSV es exclusivamente para replay/local. Producción usa vistas RO.
No se reconstruye la fecha de cancelación: el kit no contiene ese evento.
"""
import csv
import functools
import hashlib
import json
import os
import statistics
import threading
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from agentes.consultas import conectar
from contratos.consulta import ConsultaRegistrada

VERSION = "cliente-metricas-3"
POLITICA_DESDE = date(2026, 1, 1)
LIMITACION = "Cancelación, cupo y clase ABC son la foto actual del maestro de clientes; no hay versiones históricas de esos atributos."
BODEGAS = {"Medellín": "BOD-MDE", "Pereira": "BOD-MDE", "Barranquilla": "BOD-MDE",
           "Cartagena": "BOD-MDE", "Bogotá": "BOD-BOG", "Bucaramanga": "BOD-BOG", "Cali": "BOD-BOG"}
MARGENES = {"Hogar": 25, "Aseo": 22, "Alimentos": 15, "Bebidas": 18,
            "Cuidado personal": 25, "Mascotas": 22, "Papelería": 28}
TOPES = {"Grandes superficies": 18, "Mayoristas": 15, "Minoristas": 10, "Institucional": 12}


def decimal(v):
    return Decimal(str(v))


def fecha(v):
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def evidencia(nombre, corte, filas, parametros=None):
    columnas = list(filas[0]) if filas else []
    contenido = json.dumps([VERSION, nombre, str(corte), parametros, filas], sort_keys=True, default=str)
    huella = hashlib.sha256(contenido.encode()).hexdigest()
    return ConsultaRegistrada(query_id=f"QC-{huella[:20]}", nombre=nombre,
        parametros={"corte": str(corte), "formula_version": VERSION, **(parametros or {})},
        fecha_corte=corte, columnas=columnas,
        filas=[[float(v) if isinstance(v, Decimal) else str(v) if isinstance(v, date) else v
                for v in row.values()] for row in filas], sql_hash=huella,
        ejecutada_en=datetime.now(timezone.utc))


class Snapshot:
    def __init__(self, corte, pedidos, lineas, clientes, facturas=(), pagos=(), stock=(), precios=(), costos=()):
        self.corte = corte
        self.pedidos = [r for r in pedidos if fecha(r['fecha']) <= corte]
        self.lineas = [r for r in lineas if fecha(r['fecha']) <= corte]
        self.clientes = {r['cliente_id']: r for r in clientes if fecha(r['fecha_alta']) <= corte}
        self.facturas = [r for r in facturas if fecha(r['fecha_factura']) <= corte]
        self.pagos = [r for r in pagos if fecha(r['fecha_pago']) <= corte]
        self.stock = [r for r in stock if corte-timedelta(days=29) <= fecha(r['fecha']) <= corte]
        self.precios = [r for r in precios if fecha(r['fecha_vigencia']) <= corte]
        self.costos = [r for r in costos if fecha(r['fecha_vigencia']) <= corte]
        self.por_cliente = defaultdict(list)
        self.lineas_cliente = defaultdict(list)
        for r in self.pedidos:
            if r['estado'] != 'Cancelado': self.por_cliente[r['cliente_id']].append(r)
        for r in self.lineas:
            if r['estado'] != 'Cancelado': self.lineas_cliente[r['cliente_id']].append(r)
        self.inicio = min((fecha(r['fecha']) for r in self.pedidos), default=corte)
        payload = [self.pedidos, self.lineas, self.clientes, self.facturas, self.pagos,
                   self.stock, self.precios, self.costos]
        self.version = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()
        self.cache = {}

    def actividad(self, cid):
        pedidos = self.por_cliente[cid]
        fechas = sorted(fecha(r['fecha']) for r in pedidos)
        dias = sorted(set(fechas))
        intervalos = [(b-a).days for a,b in zip(dias,dias[1:])]
        media = (fechas[-1]-fechas[0]).days/(len(fechas)-1) if len(fechas)>1 else None
        media_dias = statistics.mean(intervalos) if intervalos else None
        cv = statistics.stdev(intervalos)/media_dias if len(intervalos)>1 and media_dias else None
        ultima = dias[-1] if dias else None
        r = {"cliente_id": cid, "pedidos": len(pedidos), "dias_compra": len(dias),
             "ultima_compra": ultima, "intervalo_prom_dias": round(media,4) if media else None,
             "intervalo_mediano_dias": statistics.median(intervalos) if intervalos else None,
             "cv": round(cv,4) if cv is not None else None,
             "dias_sin_comprar": (self.corte-ultima).days if ultima else None,
              "veces_intervalo": (self.corte-ultima).days/media if media else None,
              "intervalo_dias_distintos": media_dias,
              "incumple_regla_cadencia": len(fechas)>=10 and bool(media) and
                  (self.corte-ultima).days*(len(fechas)-1)>3*(fechas[-1]-fechas[0]).days,
              "historial_suficiente": len(pedidos)>=10 and bool(media), "limitacion": LIMITACION}
        for n in (30,60,90):
            seleccion = [x for x in self.lineas_cliente[cid] if fecha(x['fecha'])>self.corte-timedelta(days=n)]
            r[f'pedidos_{n}d'] = len({x['pedido_id'] for x in seleccion})
            r[f'ventas_{n}d_cop'] = round(sum((decimal(x['valor_neto']) for x in seleccion), Decimal(0)))
        return r

    def exposicion(self,cid):
        a=self.actividad(cid); ultima=a['ultima_compra']; desde=ultima-timedelta(days=89) if ultima else self.corte
        filas=[r for r in self.lineas_cliente[cid] if desde<=fecha(r['fecha'])<=ultima] if ultima else []
        ventas=sum((decimal(r['valor_neto']) for r in filas),Decimal(0))
        margen=sum((decimal(r['valor_neto'])-decimal(r['cantidad'])*decimal(r['costo_unitario']) for r in filas),Decimal(0))
        suficiente=ultima is not None and (ultima-max(self.inicio,fecha(self.clientes[cid]['fecha_alta']))).days>=89
        return {'cliente_id':cid,'inicio_referencia':desde,'fin_referencia':ultima,
                'ventas_base_90d_cop':round(ventas),'margen_base_90d_cop':round(margen),
                'exposicion_30d_cop':max(0,round(ventas/3)) if suficiente else None,
                'margen_referencia_30d_cop':round(margen/3) if suficiente else None,
                'supuesto':'Continuidad del ritmo de los últimos días activos; no es beneficio atribuible ni pérdida confirmada.'}

    def cartera(self,cid):
        pagado=defaultdict(Decimal)
        for p in self.pagos: pagado[p['factura_id']]+=decimal(p['valor'])
        abiertas=[(f,max(Decimal(0),decimal(f['valor_total'])-pagado[f['factura_id']]))
                  for f in self.facturas if f['cliente_id']==cid]
        abiertas=[(f,s) for f,s in abiertas if s>0]
        dias=max(((self.corte-fecha(f['fecha_vencimiento'])).days for f,s in abiertas),default=0)
        cliente=self.clientes[cid]; saldo=sum((s for f,s in abiertas),Decimal(0))
        return {'cliente_id':cid,'segmento':cliente['segmento'],'saldo_abierto_cop':round(saldo),
                'saldo_vencido_cop':round(sum((s for f,s in abiertas if fecha(f['fecha_vencimiento'])<self.corte),Decimal(0))),
                'max_dias_vencido':max(0,dias),'cupo_cop':decimal(cliente['cupo_credito']),
                'supera_cupo':saldo>decimal(cliente['cupo_credito']),
                'restriccion': 'politica_no_disponible' if self.corte<POLITICA_DESDE else
                               'bloqueo_despachos' if dias>60 else 'solo_contado' if dias>30 else 'sin_restriccion_por_mora',
                'politica_vigente':self.corte>=POLITICA_DESDE}

    def productos(self,cid):
        grupos=defaultdict(list)
        for r in self.lineas_cliente[cid]: grupos[r['sku']].append(r)
        resultado=[]
        bodega=BODEGAS.get(self.clientes[cid]['ciudad'])
        for sku,ls in grupos.items():
            ls.sort(key=lambda r:fecha(r['fecha'])); ultimo=ls[-1]
            stock=[r for r in self.stock if r['sku']==sku and r['bodega_id']==bodega]
            hoy=next((r for r in stock if fecha(r['fecha'])==self.corte),None)
            demanda=sum(float(r['salidas']) for r in stock)/30 if len({fecha(r['fecha']) for r in stock})==30 else None
            cobertura=float(hoy['existencia_final'])/demanda if hoy and demanda else None
            precios=sorted((r for r in self.precios if r['sku']==sku),key=lambda r:fecha(r['fecha_vigencia']))
            costos=sorted((r for r in self.costos if r['sku']==sku),key=lambda r:fecha(r['fecha_vigencia']))
            resultado.append({'sku':sku,'linea':ultimo['linea'],'bodega_id':bodega,
                'ventas_historicas_cop':round(sum(decimal(r['valor_neto']) for r in ls)),
                'ultima_compra_sku':fecha(ultimo['fecha']),
                'precio_anterior':decimal(ultimo['precio_unitario']),
                'precio_actual':decimal(precios[-1]['precio_lista']) if precios else None,
                'costo_actual':decimal(costos[-1]['costo_unitario']) if costos else None,
                'descuento_anterior_pct':decimal(ultimo['descuento_pct']),
                'existencia':float(hoy['existencia_final']) if hoy else None,
                'cobertura_dias':round(cobertura,2) if cobertura is not None else None,
                'baja_cobertura':cobertura is not None and cobertura<{'A':10,'B':7,'C':5}[ultimo['clase_abc']],
                'margen_minimo_pct':MARGENES[ultimo['linea']]})
        return sorted(resultado,key=lambda r:-r['ventas_historicas_cop'])[:10]

    def consulta(self,nombre,cid):
        key=(nombre,cid)
        if key not in self.cache:
            from datos.churn import cohortes, mezcla, mora_previa, precios, senales, ventanas
            catalogo={'actividad_cliente':lambda:[self.actividad(cid)],'exposicion_comercial':lambda:[self.exposicion(cid)],
                      'contexto_cartera':lambda:[self.cartera(cid)],'productos_habituales':lambda:self.productos(cid),
                      'ventanas_churn':lambda:ventanas(self,cid),
                      'senales_churn':lambda:[senales(self,cid)],
                      'mezcla_y_migracion':lambda:mezcla(self,cid),
                      'precios_canasta':lambda:[precios(self,cid)],
                      'mora_previa':lambda:mora_previa(self,cid),
                      'historial_compras':lambda:[{'fecha':fecha(p['fecha']),'pedido_id':p['pedido_id']}
                          for p in sorted(self.por_cliente[cid],key=lambda x:fecha(x['fecha']))]}
            if nombre=='cohortes_churn':
                shared=(nombre,'*')
                if shared not in self.cache:
                    self.cache[shared]=evidencia(nombre,self.corte,cohortes(self),{'data_version':self.version})
                return self.cache[shared]
            if nombre not in catalogo: raise ValueError('Consulta no permitida')
            self.cache[key]=evidencia(nombre,self.corte,catalogo[nombre](),{'cliente_id':cid,'data_version':self.version})
        return self.cache[key]


def cargar_csv(raiz: Path,corte:date):
    raiz=raiz/'datos'/'csv'
    def leer(nombre):
        with (raiz/f'{nombre}.csv').open(encoding='utf-8-sig',newline='') as f:
            yield from csv.DictReader(f)
    pedidos=[{k:r[k] for k in ('pedido_id','fecha','cliente_id','vendedor_id','ciudad','estado','canal')}
             for r in leer('pedidos') if fecha(r['fecha'])<=corte]
    por_id={r['pedido_id']:r for r in pedidos}
    productos={r['sku']:r for r in leer('productos')}
    lineas=[]
    for r in leer('pedidos_detalle'):
        if r['pedido_id'] in por_id:
            lineas.append({**por_id[r['pedido_id']],**r,'linea':productos[r['sku']]['linea'],
                           'clase_abc':productos[r['sku']]['clase_abc'],
                           'proveedor_id':productos[r['sku']]['proveedor_id']})
    clientes=[{k:r[k] for k in ('cliente_id','segmento','vendedor_id','ciudad','fecha_alta','plazo_dias','cupo_credito')}
              for r in leer('clientes')]
    return Snapshot(corte,pedidos,lineas,clientes,leer('facturas'),leer('pagos'),leer('inventario_diario'),
                    leer('lista_precios'),leer('costos_proveedor'))


def cargar_postgres(url,corte):
    with conectar(url, limite_s=60) as c:
        def leer(vista,campo):
            from psycopg import sql
            q=sql.SQL('SELECT * FROM centinela.{} WHERE {} <= %s').format(sql.Identifier(vista),sql.Identifier(campo))
            parametros=(corte,)
            if vista=='v_stock_historico':
                q+=sql.SQL(' AND fecha > %s'); parametros=(corte,corte-timedelta(days=30))
            cur=c.execute(q,parametros); columnas=[d.name for d in cur.description]
            return [dict(zip(columnas,r)) for r in cur.fetchall()]
        return Snapshot(corte,leer('v_eventos_pedidos','fecha'),leer('v_lineas_cliente','fecha'),
            leer('v_catalogo_cliente','fecha_alta'),leer('v_facturas','fecha_factura'),leer('v_pagos','fecha_pago'),
            leer('v_stock_historico','fecha'),leer('v_precios_historicos','fecha_vigencia'),leer('v_costos_historicos','fecha_vigencia'))


class FuenteCacheada:
    """Reutiliza el Snapshot de un corte durante unos minutos: leer las vistas de una base remota tarda segundos y
    cada pantalla pide el suyo. `refrescar` obliga a releer (al revisar datos nuevos). El Snapshot no se modifica
    tras construirse; su `cache` de cálculos es compartible."""
    VIGENCIA_S = 300
    CORTES = 2

    def __init__(self, cargar):
        self._cargar = cargar
        self._candado = threading.Lock()
        self._guardados: dict[date, tuple[float, Snapshot]] = {}

    def __call__(self, corte):
        with self._candado:
            guardado = self._guardados.pop(corte, None)
            if guardado is None or time.monotonic() - guardado[0] > self.VIGENCIA_S:
                guardado = (time.monotonic(), self._cargar(corte))
            self._guardados[corte] = guardado
            while len(self._guardados) > self.CORTES:
                self._guardados.pop(next(iter(self._guardados)))
            return guardado[1]

    def refrescar(self):
        with self._candado:
            self._guardados.clear()


@functools.cache
def _fuente(modo, ubicacion):
    cargar = cargar_csv if modo == 'csv' else cargar_postgres
    return FuenteCacheada(lambda corte: cargar(Path(ubicacion) if modo == 'csv' else ubicacion, corte))


def fuente_configurada():
    """La API, el monitor y los agentes comparten la misma fuente y su caché."""
    if os.getenv('CENTINELA_DATOS')=='csv':
        return _fuente('csv', os.environ['KIT_DIR'])
    if os.getenv('DATABASE_URL'):
        return _fuente('postgres', os.environ['DATABASE_URL'])
    return None
