"""Genera hechos comerciales conforme avanza el reloj virtual."""

from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta, timezone
from heapq import heappop, heappush
from itertools import count
from random import Random


COLOMBIA = timezone(timedelta(hours=-5))
DIA = timedelta(days=1)
VERSION_GENERADOR = 2
PRODUCTOS = {
    "HOG-01": ("hogar", 85_000, 112_000, "PR-01"),
    "HOG-02": ("hogar", 48_000, 65_000, "PR-01"),
    "FER-01": ("ferreteria", 36_000, 49_000, "PR-02"),
    "FER-02": ("ferreteria", 63_000, 89_000, "PR-03"),
}
CLIENTES = {
    f"C-{numero:02}": ("A" if numero <= 6 else "B", "minorista" if numero % 2 else "mayorista")
    for numero in range(1, 13)
}
TOPES = {"minorista": (10, 13), "mayorista": (15, 18)}
CUPO_COP = 30_000_000


@dataclass(frozen=True)
class Evento:
    id_evento: str
    tipo: str
    entidad_id: str
    fuente: str
    ocurrio_en: str
    conocido_en: str
    datos: dict


@dataclass(frozen=True)
class Incidente:
    tipo: str
    entidades: tuple[str, ...]
    desde: datetime
    hasta: datetime
    magnitud: float


@dataclass
class Pedido:
    id: str
    cliente: str
    sku: str
    bodega: str
    vendedor: str
    canal: str
    unidades: int
    lista: int
    precio: int
    descuento: int
    vence: datetime
    estado: str = "solicitado"
    credito: bool = False

    @property
    def neto(self):
        return self.precio * self.unidades * (100 - self.descuento) // 100

    @property
    def total(self):
        return (self.neto * 119 + 50) // 100


@dataclass
class Compra:
    id: str
    sku: str
    bodega: str
    pendientes: int
    vence: datetime


@dataclass
class Factura:
    id: str
    cliente: str
    importe: int
    vence: datetime
    pagada: bool = False


@dataclass(frozen=True)
class Configuracion:
    inicio: date
    dias: int = 7
    historial: int = 56
    semilla: int = 7
    perfil: str = "habitual"
    intensidad: float = 1.0
    duracion: float = 1.0
    crecimiento_semanal: float = 0.03
    incidentes: bool = True

    def __post_init__(self):
        if not 1 <= self.dias <= 365 or not 0 <= self.historial <= 365:
            raise ValueError("Use entre 1 y 365 días y entre 0 y 365 días de historial")
        if not 0.25 <= self.intensidad <= 3 or not 0.25 <= self.duracion <= 3:
            raise ValueError("La intensidad y la duración deben estar entre 0,25 y 3")
        if self.perfil not in ("habitual", "campana"):
            raise ValueError("Perfil desconocido")
        if not 0 <= self.crecimiento_semanal <= 0.15:
            raise ValueError("El crecimiento semanal debe estar entre 0 y 0,15")


class Operacion:
    def __init__(self, config: Configuracion, corrida: str):
        self.config = config
        self.corrida = corrida
        self.inicio = datetime.combine(config.inicio, time.min, COLOMBIA)
        self.fin = self.inicio + config.dias * DIA
        self.reloj = self.inicio - config.historial * DIA
        self.azar = Random(config.semilla)
        self.agenda: list[tuple[datetime, int, Callable, tuple]] = []
        self.orden = count()
        self.secuencia = count(1)
        self.identidades = count(1)
        self.emitidos: list[Evento] = []
        self.costos = {sku: ficha[1] for sku, ficha in PRODUCTOS.items()}
        self.precios = {sku: ficha[2] for sku, ficha in PRODUCTOS.items()}
        self.stock = {(sku, bodega): 90 for sku in PRODUCTOS for bodega in ("A", "B")}
        self.compras: dict[tuple[str, str], Compra] = {}
        self.facturas: dict[str, Factura] = {}
        self.bloqueos: set[str] = set()
        self.pedidos: dict[str, Pedido] = {}
        # El perfil altera demanda y capacidad, antes de que esa actividad llegue a observarse.
        campana_desde = self.inicio + self.azar.uniform(0, min(3, config.dias - 1)) * DIA
        self.campana = (campana_desde, campana_desde + self.azar.uniform(1.5, 3) * config.duracion * DIA)
        self.incidentes = tuple(self._elegir_incidentes()) if config.incidentes else ()
        self.afectaciones: dict[str, dict] = {}

    def _nuevo_id(self, prefijo):
        return f"{prefijo}-{next(self.identidades):06}"

    def _elegir_incidentes(self):
        azar = self.azar
        sku_quiebre = azar.choice(("HOG-01", "HOG-02"))
        sku_margen = azar.choice(tuple(PRODUCTOS))
        perfiles = [
            ("erosion_margen", (sku_margen,), (8, 36), (0.07, 0.22)),
            ("mora_creciente", (azar.choice(("C-01", "C-02", "C-04")),), (6, 26), (0.40, 0.84)),
            ("quiebre_stock", (sku_quiebre, azar.choice(("A", "B"))), (1, 6), (0.28, 0.73)),
            ("descuentos_fuera_politica", (azar.choice(("V-01", "V-02")),), (3, 15), (0.48, 0.85)),
            ("fuga_cliente", ("C-03",), (7, 25), (0.72, 1.0)),
            ("venta_bajo_costo", (azar.choice(tuple(PRODUCTOS)),), (2, 12), (0.12, 0.24)),
        ]
        for tipo, entidades, dias, magnitud in perfiles:
            # La pausa del comprador puede haber comenzado antes del primer día de observación.
            minimo = -min(6, self.config.historial) if tipo == "fuga_cliente" else 0
            maximo = max(minimo, min(self.config.dias * 0.65, 5))
            desde = self.inicio + azar.uniform(minimo, maximo) * DIA
            hasta = desde + azar.uniform(*dias) * self.config.duracion * DIA
            yield Incidente(tipo, entidades, desde, hasta, azar.uniform(*magnitud) * self.config.intensidad)

    def _activo(self, tipo, *entidades):
        return next(
            (incidente for incidente in self.incidentes
             if incidente.tipo == tipo and incidente.entidades == entidades
             and incidente.desde <= self.reloj < incidente.hasta),
            None,
        )

    def _en_campana(self, cuando):
        return self.config.perfil == "campana" and self.campana[0] <= cuando < self.campana[1]

    def _afectar(self, incidente):
        ahora = self.reloj.isoformat()
        registro = self.afectaciones.setdefault(incidente.tipo, {"primera": ahora, "ocurrencias": 0})
        registro["ultima"] = ahora
        registro["ocurrencias"] += 1

    def _agendar(self, cuando, accion, *datos):
        if cuando < self.reloj:
            raise ValueError("La agenda de la operación no puede retroceder")
        heappush(self.agenda, (cuando, next(self.orden), accion, datos))

    def _emitir(self, tipo, entidad, fuente, ocurrido=None, **datos):
        self.emitidos.append(Evento(
            f"{self.corrida}-{next(self.secuencia):08}", tipo, entidad, fuente,
            (ocurrido or self.reloj).isoformat(), self.reloj.isoformat(), datos,
        ))

    def _hora_de_turno(self, cuando, apertura=8, cierre=18):
        inicio = datetime.combine(cuando.date(), time(apertura), COLOMBIA)
        fin = datetime.combine(cuando.date(), time(cierre), COLOMBIA)
        if cuando >= fin:
            inicio += DIA
        if cuando < inicio:
            return inicio + timedelta(minutes=self.azar.randint(5, 55))
        return cuando

    def _programar_dia(self):
        dia = self.reloj
        self._emitir("corte_operativo", dia.date().isoformat(), "calendario")
        cantidad = self.azar.randint(10, 19) * (1 if dia.weekday() < 5 else 0.55)
        semanas = (dia - self.inicio).days / 7
        cantidad *= max(0.6, 1 + semanas * self.config.crecimiento_semanal)
        compradores = tuple(cliente for cliente in CLIENTES if cliente != "C-03")
        adicionales = 0
        if self.config.perfil == "campana" and dia < self.campana[1] and dia + DIA > self.campana[0]:
            adicionales = round(cantidad * 0.65 * self.config.intensidad)
        for indice in range(round(cantidad) + adicionales):
            web = self.azar.random() < 0.34
            nocturno = web and self.azar.random() < 0.20
            minuto = self.azar.randrange(1440) if nocturno else self.azar.randrange(8 * 60, 18 * 60)
            cuando = dia + timedelta(minutes=minuto)
            if indice < round(cantidad) or self._en_campana(cuando):
                self._agendar(cuando, self._solicitar, self.azar.choice(compradores), web)
        if (dia.date() - self.inicio.date()).days % 2 == 0:
            hora = dia + timedelta(minutes=self.azar.randrange(8 * 60, 16 * 60))
            self._agendar(hora, self._solicitar, "C-03", False)

    def _solicitar(self, cliente, web):
        fuga = self._activo("fuga_cliente", cliente)
        if fuga and self.azar.random() < min(1, fuga.magnitud):
            self._afectar(fuga)
            return
        azar = self.azar
        bodega, segmento = CLIENTES[cliente]
        campana = self._en_campana(self.reloj)
        sku = azar.choice(("HOG-01", "HOG-02", "HOG-01", "FER-01") if campana else tuple(PRODUCTOS))
        vendedor = "V-01" if bodega == "A" else "V-02"
        habitual, especial = TOPES[segmento]
        descuento = azar.randint(0, habitual)
        if azar.random() < 0.07:
            descuento = azar.randint(habitual + 1, especial)
        incidencia = self._activo("descuentos_fuera_politica", vendedor)
        if incidencia and azar.random() < min(0.93, incidencia.magnitud):
            descuento = especial + azar.randint(1, max(1, round(5 * self.config.intensidad)))
            self._afectar(incidencia)
        unidades = azar.randint(3, 15)
        if campana and sku.startswith("HOG"):
            unidades += azar.randint(0, max(1, round(8 * self.config.intensidad)))
        plazo = timedelta(hours=azar.randint(48, 108))
        lista = self.precios[sku]
        pedido = Pedido(
            self._nuevo_id("PED"), cliente, sku, bodega, vendedor,
            "web" if web else "comercial", unidades, lista, lista, descuento, self.reloj + plazo,
        )
        self.pedidos[pedido.id] = pedido
        precio_desactualizado = self._activo("venta_bajo_costo", sku)
        if precio_desactualizado and web:
            pedido.precio = round(self.costos[sku] * (1 - min(0.5, precio_desactualizado.magnitud)))
            self._afectar(precio_desactualizado)
        self._emitir("solicitud_recibida", pedido.id, "cliente", cliente=cliente, sku=sku, cantidad=unidades,
                     bodega=bodega, segmento=segmento, entrega_solicitada=pedido.vence.isoformat())
        if descuento > especial:
            # El canal externo acredita un envío que ocurrió fuera de la revisión previa.
            self._agendar(self.reloj + timedelta(minutes=azar.randint(4, 55)), self._emitir_oferta, pedido, "externo")
        elif descuento > habitual:
            pedido.estado = "en_revision"
            self._emitir("revision_solicitada", pedido.id, "comercial", version=1, descuento_pct=descuento)
            hora = self._hora_de_turno(self.reloj + timedelta(minutes=azar.randint(16, 210)))
            self._agendar(hora, self._revisar_oferta, pedido)
        else:
            hora = self.reloj + timedelta(minutes=azar.randint(1, 90))
            if not web:
                hora = self._hora_de_turno(hora)
            self._agendar(hora, self._emitir_oferta, pedido, "ordinario")
        self._agendar(pedido.vence, self._vencer_pedido, pedido)

    def _revisar_oferta(self, pedido):
        if pedido.estado != "en_revision":
            return
        aprobado = self.azar.random() < 0.84
        self._emitir("revision_resuelta", pedido.id, "supervision_comercial", version=1,
                     decision="autorizar" if aprobado else "rechazar")
        if aprobado:
            self._emitir_oferta(pedido, "autorizado")
        else:
            pedido.estado = "rechazado"

    def _emitir_oferta(self, pedido, revision):
        if pedido.estado not in ("solicitado", "en_revision"):
            return
        pedido.estado = "cotizado"
        canal = "canal_externo" if revision == "externo" else pedido.canal
        vence_oferta = min(pedido.vence, self.reloj + timedelta(hours=self.azar.uniform(6, 30)))
        self._emitir("cotizacion_enviada", pedido.id, canal, version=1, cliente=pedido.cliente,
                     sku=pedido.sku, lista_unitaria_cop=pedido.lista, precio_unitario_cop=pedido.precio,
                     descuento_pct=pedido.descuento, vendedor=pedido.vendedor,
                     vence_en=vence_oferta.isoformat(), autorizacion="revision-1" if revision == "autorizado" else None)
        self._agendar(vence_oferta, self._vencer_oferta, pedido)
        if self.azar.random() < 0.94:
            self._agendar(self.reloj + timedelta(minutes=self.azar.randint(5, 230)), self._aceptar, pedido)

    def _vencer_oferta(self, pedido):
        if pedido.estado == "cotizado":
            pedido.estado = "oferta_vencida"
            self._emitir("cotizacion_vencida", pedido.id, "calendario_comercial", version=1)

    def _aceptar(self, pedido):
        if pedido.estado != "cotizado":
            return
        pedido.estado = "aceptado"
        credito = pedido.credito = self.azar.random() < 0.42
        self._emitir("cotizacion_aceptada", pedido.id, "cliente", version=1, forma_pago="credito" if credito else "contado")
        hora = self._hora_de_turno(self.reloj + timedelta(minutes=self.azar.randint(5, 90)))
        self._agendar(hora, self._confirmar, pedido, credito)

    def _confirmar(self, pedido, credito):
        if pedido.estado != "aceptado":
            return
        abiertas = self._facturas_abiertas(pedido.cliente)
        mora = max((self._dias_mora(factura) for factura in abiertas), default=0)
        comprometido = sum(
            previo.total for previo in self.pedidos.values()
            if previo.cliente == pedido.cliente and previo.estado == "confirmado" and previo.credito
        ) if credito else 0
        expuesto = sum(factura.importe for factura in abiertas) + comprometido
        if pedido.cliente in self.bloqueos or (mora > 30 and credito) or (credito and expuesto + pedido.total > CUPO_COP):
            pedido.estado = "pendiente_financiero"
            self._emitir("confirmacion_pendiente", pedido.id, "comercial", motivo="condicion_financiera",
                         dias_mora=mora, expuesto_cop=expuesto, cupo_cop=CUPO_COP)
            return
        clave = pedido.sku, pedido.bodega
        if self.stock[clave] < pedido.unidades:
            self._emitir("confirmacion_pendiente", pedido.id, "comercial", motivo="stock", disponible=self.stock[clave])
            self._reponer(clave)
            demora = timedelta(hours=self.azar.randint(4, 10))
            self._agendar(self._hora_de_turno(self.reloj + demora), self._confirmar, pedido, credito)
            return
        pedido.estado = "confirmado"
        antes = self.stock[clave]
        self.stock[clave] -= pedido.unidades
        self._emitir("pedido_confirmado", pedido.id, "comercial", cliente=pedido.cliente, sku=pedido.sku,
                     bodega=pedido.bodega, cantidad=pedido.unidades, disponible=self.stock[clave], version=1)
        if antes > 36 >= self.stock[clave]:
            self._emitir("stock_bajo_umbral", ":".join(clave), "bodega", sku=pedido.sku,
                         bodega=pedido.bodega, disponible=self.stock[clave], umbral=36)
        if self.stock[clave] <= 36:
            self._reponer(clave)
        if credito:
            self._programar_despacho(pedido, credito)
        else:
            self._facturar(pedido, credito)

    def _programar_despacho(self, pedido, credito):
        hora = self._hora_de_turno(self.reloj + timedelta(hours=self.azar.uniform(1, 12)), cierre=20)
        self._agendar(hora, self._despachar, pedido, credito)

    def _vencer_pedido(self, pedido):
        if pedido.estado in ("solicitado", "en_revision", "cotizado", "aceptado", "pendiente_financiero"):
            pedido.estado = "vencido"
            self._emitir("ventana_vencida", pedido.id, "calendario_comercial")
        elif pedido.estado in ("confirmado", "despachado"):
            self._emitir("entrega_atrasada", pedido.id, "calendario_logistico", estado=pedido.estado)

    def _despachar(self, pedido, credito):
        if pedido.cliente in self.bloqueos:
            self._emitir("despacho_pendiente", pedido.id, "logistica", motivo="bloqueo_financiero")
            hora = self._hora_de_turno(self.reloj + DIA, cierre=20)
            self._agendar(hora, self._despachar, pedido, credito)
            return
        pedido.estado = "despachado"
        self._emitir("pedido_despachado", pedido.id, "logistica", sku=pedido.sku, cantidad=pedido.unidades, bodega=pedido.bodega)
        demora = self.azar.uniform(3, 26)
        if self._en_campana(self.reloj):
            demora += self.azar.uniform(1, 10) * self.config.intensidad
        self._agendar(self._hora_de_turno(self.reloj + timedelta(hours=demora), cierre=21), self._entregar, pedido)
        if credito:
            self._facturar(pedido, credito)

    def _entregar(self, pedido):
        pedido.estado = "entregado"
        self._emitir("pedido_entregado", pedido.id, "logistica", a_tiempo=self.reloj <= pedido.vence)

    def _facturar(self, pedido, credito):
        # El costo registrado en la venta queda fijado aunque el catálogo cambie después.
        vence = self.reloj + (self.azar.choice((15, 21, 30)) * DIA if credito else DIA)
        factura = Factura(self._nuevo_id("FAC"), pedido.cliente, pedido.total, vence)
        self.facturas[factura.id] = factura
        self._emitir("venta_facturada", factura.id, "facturacion", pedido_id=pedido.id, cliente=pedido.cliente,
                     sku=pedido.sku, linea=PRODUCTOS[pedido.sku][0], vendedor=pedido.vendedor, cantidad=pedido.unidades,
                     precio_unitario_cop=pedido.precio, costo_unitario_cop=self.costos[pedido.sku],
                     descuento_pct=pedido.descuento, neto_cop=pedido.neto, total_cop=pedido.total, vence_en=vence.isoformat(),
                     forma_pago="credito" if credito else "contado")
        self._agendar(vence, self._vencer_factura, factura)
        if credito:
            for tramo in (16, 31, 61):
                corte = datetime.combine(vence.date() + tramo * DIA, time.min, COLOMBIA)
                self._agendar(corte, self._cambiar_tramo, factura, tramo)
        dias_pago = self.azar.choices((-3, -1, 0, 2, 5), (30, 35, 23, 9, 3))[0] if credito else 0
        hora = vence + dias_pago * DIA
        if not credito:
            hora = self.reloj + timedelta(minutes=self.azar.randint(2, 160))
        self._agendar(hora, self._pagar, factura, None if credito else pedido)

    def _vencer_factura(self, factura):
        if not factura.pagada:
            self._emitir("factura_vencida", factura.id, "calendario_financiero", cliente=factura.cliente, saldo_cop=factura.importe)

    def _facturas_abiertas(self, cliente):
        return [factura for factura in self.facturas.values() if factura.cliente == cliente and not factura.pagada]

    def _dias_mora(self, factura):
        return (self.reloj.date() - factura.vence.date()).days

    def _cambiar_tramo(self, factura, tramo):
        if factura.pagada:
            return
        self._emitir("tramo_mora_alcanzado", factura.id, "calendario_financiero", cliente=factura.cliente,
                     dias_mora=tramo, saldo_cop=factura.importe)
        if tramo == 61 and factura.cliente not in self.bloqueos:
            self.bloqueos.add(factura.cliente)
            self._emitir("bloqueo_despacho_aplicado", factura.cliente, "cartera", factura_id=factura.id)

    def _pagar(self, factura, contado):
        mora = self._activo("mora_creciente", factura.cliente) if contado is None else None
        if mora and self.azar.random() < min(0.96, mora.magnitud):
            self._afectar(mora)
            self._agendar(mora.hasta + timedelta(hours=self.azar.uniform(2, 72)), self._pagar, factura, contado)
            return
        self._emitir("pago_informado", factura.id, "banco", cliente=factura.cliente, importe_cop=factura.importe)
        demora = self.azar.choices((15, 75, 300, 900), (55, 32, 11, 2))[0]
        hora = self._hora_de_turno(self.reloj + timedelta(minutes=demora))
        self._agendar(hora, self._verificar_pago, factura, self.reloj, contado)

    def _verificar_pago(self, factura, pagado_en, contado):
        factura.pagada = True
        self._emitir("pago_verificado", factura.id, "cartera", ocurrido=pagado_en, cliente=factura.cliente,
                     importe_cop=factura.importe, saldo_cop=0)
        if contado is not None:
            self._programar_despacho(contado, False)
        if factura.cliente in self.bloqueos and self._bloqueo_saneado(factura.cliente):
            hora = self._hora_de_turno(self.reloj + timedelta(hours=self.azar.uniform(1, 28)))
            self._agendar(hora, self._levantar_bloqueo, factura.cliente)

    def _bloqueo_saneado(self, cliente):
        return all(self._dias_mora(factura) <= 60 for factura in self._facturas_abiertas(cliente))

    def _levantar_bloqueo(self, cliente):
        if cliente in self.bloqueos and self._bloqueo_saneado(cliente):
            self.bloqueos.remove(cliente)
            self._emitir("bloqueo_despacho_levantado", cliente, "direccion_financiera")

    def _reponer(self, clave):
        if clave in self.compras:
            return
        sku, bodega = clave
        orden = Compra(self._nuevo_id("OC"), sku, bodega, self.azar.randint(76, 100),
                       self.reloj + timedelta(hours=self.azar.randint(24, 49)))
        self.compras[clave] = orden
        self._emitir("oc_emitida", orden.id, "compras", sku=sku, bodega=bodega, cantidad=orden.pendientes,
                     proveedor=PRODUCTOS[sku][3], vence_en=orden.vence.isoformat())
        self._agendar(orden.vence, self._vencer_oc, orden)
        hora = orden.vence + timedelta(hours=self.azar.uniform(-15, 7))
        self._agendar(self._hora_de_turno(hora, apertura=7), self._recepcionar, orden)

    def _vencer_oc(self, orden):
        if orden.pendientes:
            self._emitir("oc_vencida", orden.id, "calendario_abastecimiento", sku=orden.sku, bodega=orden.bodega,
                         pendientes=orden.pendientes)

    def _recepcionar(self, orden):
        clave = orden.sku, orden.bodega
        incidente = self._activo("quiebre_stock", *clave)
        if incidente:
            self._afectar(incidente)
            unidades = round(orden.pendientes * (1 - min(0.96, incidente.magnitud)))
        else:
            unidades = orden.pendientes
        if unidades:
            orden.pendientes -= unidades
            self.stock[clave] += unidades
            self._emitir("recepcion_registrada", orden.id, "bodega", sku=orden.sku, bodega=orden.bodega,
                         cantidad=unidades, pendientes=orden.pendientes, disponible=self.stock[clave])
        if orden.pendientes:
            hora = incidente.hasta + timedelta(hours=self.azar.uniform(2, 28))
            self._agendar(self._hora_de_turno(hora, apertura=7), self._recepcionar, orden)
        else:
            del self.compras[clave]

    def _subir_costo(self, incidente):
        self._afectar(incidente)
        sku, = incidente.entidades
        nuevo = round(PRODUCTOS[sku][1] * (1 + incidente.magnitud))
        self.costos[sku] = nuevo
        self._emitir("costo_actualizado", sku, "proveedor", costo_unitario_cop=nuevo, proveedor=PRODUCTOS[sku][3])
        demora = self.azar.uniform(2, 16) * self.config.duracion * DIA
        self._agendar(self._hora_de_turno(self.reloj + demora), self._revisar_lista, sku)
        self._agendar(incidente.hasta, self._restablecer_costo, sku)

    def _revisar_lista(self, sku):
        revisado = round(self.costos[sku] * PRODUCTOS[sku][2] / PRODUCTOS[sku][1])
        if revisado != self.precios[sku]:
            self.precios[sku] = revisado
            self._emitir("lista_actualizada", sku, "comercial", lista_unitaria_cop=revisado)

    def _restablecer_costo(self, sku):
        self.costos[sku] = PRODUCTOS[sku][1]
        self._emitir("costo_actualizado", sku, "proveedor", costo_unitario_cop=self.costos[sku],
                     proveedor=PRODUCTOS[sku][3])
        self._agendar(self._hora_de_turno(self.reloj + timedelta(hours=5)), self._revisar_lista, sku)

    def _abrir(self):
        for sku, (linea, costo, precio, proveedor) in PRODUCTOS.items():
            self._emitir("producto_registrado", sku, "catalogo", linea=linea, costo_unitario_cop=costo,
                         lista_unitaria_cop=precio, proveedor=proveedor)
        for cliente, (bodega, segmento) in CLIENTES.items():
            self._emitir("cliente_registrado", cliente, "maestro_clientes", bodega=bodega, segmento=segmento, cupo_cop=CUPO_COP)
        for (sku, bodega), disponible in self.stock.items():
            self._emitir("inventario_apertura", f"{sku}:{bodega}", "bodega", sku=sku, bodega=bodega,
                         disponible=disponible)

    def eventos(self) -> Iterator[Evento]:
        """Produce hechos en orden de conocimiento, hasta el fin exclusivo de la corrida."""
        self._agendar(self.reloj, self._abrir)
        for dia in range(-self.config.historial, self.config.dias):
            self._agendar(self.inicio + dia * DIA, self._programar_dia)
        for incidente in self.incidentes:
            if incidente.tipo == "erosion_margen":
                self._agendar(incidente.desde, self._subir_costo, incidente)
        while self.agenda and self.agenda[0][0] < self.fin:
            self.reloj, _, accion, datos = heappop(self.agenda)
            accion(*datos)
            yield from self.emitidos
            self.emitidos.clear()

    def evaluacion(self):
        """Plan de afectaciones latentes y pendientes, reservado al evaluador."""
        return {
            "corrida": self.corrida,
            "version_generador": VERSION_GENERADOR,
            "configuracion": {**asdict(self.config), "inicio": self.config.inicio.isoformat()},
            "campana": [fecha.isoformat() for fecha in self.campana] if self.config.perfil == "campana" else None,
            "incidentes": [
                {**asdict(incidente), "desde": incidente.desde.isoformat(), "hasta": incidente.hasta.isoformat(),
                 "aplicaciones": self.afectaciones.get(incidente.tipo)}
                for incidente in self.incidentes
            ],
            "pendientes": {
                "acciones_programadas": len(self.agenda),
                "ordenes_de_compra": len(self.compras),
                "facturas_sin_verificacion": sum(not factura.pagada for factura in self.facturas.values()),
                "pedidos_comprometidos_sin_entrega": sum(
                    pedido.estado in ("confirmado", "despachado") for pedido in self.pedidos.values()
                ),
            },
        }
