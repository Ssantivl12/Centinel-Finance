"""Dos evoluciones del mismo generador. Solo la segunda recibe la decisión humana."""

from collections import Counter
from datetime import timedelta
from random import Random

from .decisiones import neto_objetivo
from .operacion import CLIENTES, TOPES, Operacion


class OperacionPareada(Operacion):
    """Reutiliza el azar y las identidades de cada tarea equivalente del control.

    Una cancelación no debe desplazar todas las solicitudes del siguiente día.
    El registro solo contiene estados del generador e identificadores, nunca
    resultados comerciales. Las tareas nuevas usan un generador independiente.
    """

    def __init__(self, config, corte, registro, grabar):
        super().__init__(config, "web")
        self.corte = corte
        self.registro = registro
        self.grabar = grabar
        self.repeticiones = Counter()
        self.extra = Random(f"intervencion-{config.semilla}")
        self.tarea = None

    def _agendar(self, cuando, accion, *datos):
        if cuando < self.corte:
            return super()._agendar(cuando, accion, *datos)
        super()._agendar(cuando, self._ejecutar, accion, datos)

    def _ejecutar(self, accion, datos):
        nombre = accion.__name__
        sujeto = getattr(datos[0], "id", datos[0]) if datos else self.reloj
        if nombre in ("_subir_costo", "_restablecer_costo"):
            sujeto = sujeto.entidades
        if nombre == "_solicitar":
            sujeto = (self.reloj, *datos)
        clave = (nombre, sujeto)
        self.repeticiones[clave] += 1
        clave = (*clave, self.repeticiones[clave])
        if self.grabar:
            copia = Random(0)
            copia.setstate(self.azar.getstate())
            self.tarea = self.registro[clave] = (copia, {})
        else:
            if nombre == "_resolver_oferta":
                clave = ("_aceptar", sujeto, 1)
            self.tarea = self.registro.get(clave, (self.extra, {}))
            self.azar = self.tarea[0]
        accion(*datos)

    def _nuevo_id(self, prefijo):
        if self.tarea is None:
            return super()._nuevo_id(prefijo)
        ids = self.tarea[1]
        if self.grabar:
            ids[prefijo] = super()._nuevo_id(prefijo)
        if prefijo in ids:
            return ids[prefijo]
        return super()._nuevo_id(f"{prefijo}-C")


class Intervencion(OperacionPareada):
    def __init__(self, config, caso, decision, tension):
        registro = {}
        control = OperacionPareada(config, caso.disparador.disponible, registro, True)
        for _ in control.eventos():
            pass
        super().__init__(config, caso.disparador.disponible, registro, False)
        self.caso = caso
        self.entidad = caso.entidad
        self.datos = caso.disparador.datos
        self.decision = decision
        self.accion = decision["elegida"]["id"]
        self.tension = tension
        self.activa = False
        self.aviso = None
        self.piso = None
        self.ajustados = set()

    def _emitir(self, tipo, entidad, fuente, ocurrido=None, **datos):
        if self.activa and self.caso.flujo == "descuentos" and entidad == self.entidad and "version" in datos:
            datos["version"] = 2
        super()._emitir(tipo, entidad, fuente, ocurrido, **datos)
        if tipo == "pago_informado" and entidad == self.entidad:
            self.aviso = self.reloj
        if self.emitidos[-1].id_evento == self.caso.disparador.id:
            self._agendar(self.reloj, self._intervenir)

    def _despues(self, horas, accion, *args):
        self._agendar(self.reloj + timedelta(hours=horas), accion, *args)

    def _intervenir(self):
        self.activa = True
        self.corrida = "web-con"
        self._emitir("decision_registrada", self.entidad, self.decision["rol"],
                     origen=self.caso.disparador.id, accion=self.decision["elegida"]["titulo"])
        flujo = self.caso.flujo
        if flujo == "fuga":
            if self.accion == "llamar":
                self._despues(24, self._emitir, "contacto_realizado", self.entidad, "comercial")
                self._despues(48, self._respuesta)
            else:
                self._despues(168, self._emitir, "pausa_revisada", self.entidad, "comercial")
        elif flujo == "bajo-costo":
            horas = (1 if self.accion == "ahora" else 8) + (3 if self.tension else 0)
            self._despues(horas, self._emitir, "perdida_revisada", self.entidad, "gerencia")
        elif flujo == "stock" and self.accion == "acelerar":
            orden = self.compras[self.datos["sku"], self.datos["bodega"]]
            if orden.id == self.entidad:
                self._despues(12, self._adelantar, orden)
        elif flujo == "descuentos":
            pedido = self.pedidos[self.entidad]
            pedido.estado = "retirado"
            self._despues(1, self._emitir, "oferta_retirada", pedido.id, "comercial")
            if self.accion != "retirar":
                self._despues(2, self._reemitir, pedido)
        elif flujo == "margen" and self.accion == "ahora":
            self.piso = neto_objetivo(self.datos)
            self._emitir("neto_aprobado", self.entidad, "gerencia", sku=self.datos["sku"], objetivo=self.piso)
        elif flujo == "mora" and self.aviso:
            self._priorizar(self.facturas[self.entidad], self.aviso, self.contado)

    def _respuesta(self):
        if self.tension:
            self._emitir("sin_respuesta", self.entidad, "comercial")
        else:
            self._solicitar(self.entidad, False, por_contacto=True)

    def _adelantar(self, orden):
        cantidad = orden.pendientes // (2 if self.tension else 1)
        if not cantidad:
            self._emitir("adelanto_cancelado", orden.id, "compras")
            return
        clave = orden.sku, orden.bodega
        orden.pendientes -= cantidad
        self.stock[clave] += cantidad
        self._emitir("recepcion_registrada", orden.id, "bodega", sku=orden.sku, bodega=orden.bodega,
                     cantidad=cantidad, pendientes=orden.pendientes, disponible=self.stock[clave],
                     flete_cop=600 * cantidad)
        if not orden.pendientes:
            del self.compras[clave]

    def _recepcionar(self, orden):
        if orden.pendientes:
            super()._recepcionar(orden)

    def _reemitir(self, pedido):
        especial = self.accion == "revisar"
        pedido.descuento = TOPES[CLIENTES[pedido.cliente][1]][int(especial)]
        if especial:
            self._emitir("revision_resuelta", pedido.id, "supervision_comercial", version=2, decision="autorizar")
        pedido.estado = "cotizado"
        self._emitir("cotizacion_enviada", pedido.id, "comercial", version=2, cliente=pedido.cliente,
                     sku=pedido.sku, lista_unitaria_cop=pedido.lista, precio_unitario_cop=pedido.precio,
                     descuento_pct=pedido.descuento, vendedor=pedido.vendedor, vence_en=pedido.vence.isoformat(),
                     autorizacion="revision-2" if especial else None)
        self._despues(2, self._resolver_oferta, pedido)

    def _resolver_oferta(self, pedido):
        if self.tension and self.accion == "corregir":
            pedido.estado = "rechazado"
            self._emitir("oferta_rechazada", pedido.id, "cliente", version=2)
        else:
            super()._aceptar(pedido)

    def _aceptar(self, pedido):
        if self.activa and pedido.id == self.entidad and self.caso.flujo == "descuentos":
            return
        if pedido.id in self.ajustados and self.tension and pedido.estado == "cotizado":
            pedido.unidades //= 2
            self._emitir("volumen_reducido", pedido.id, "cliente", cantidad=pedido.unidades, sku=pedido.sku)
        super()._aceptar(pedido)

    def _emitir_oferta(self, pedido, revision):
        if self.piso and pedido.sku == self.datos["sku"] and pedido.neto < self.piso * pedido.unidades:
            divisor = 100 - pedido.descuento
            pedido.precio = (100 * self.piso + divisor - 1) // divisor
            self.ajustados.add(pedido.id)
        super()._emitir_oferta(pedido, revision)

    def _revisar_lista(self, sku):
        if self.piso and sku == self.datos["sku"]:
            self.piso = None
            self._emitir("fin_prueba", self.entidad, "comercial", sku=sku)
        super()._revisar_lista(sku)

    def _priorizar(self, factura, pagado_en, contado):
        if self.accion == "prioridad":
            self._despues(2 if self.tension else .25, self._verificar_pago, factura, pagado_en, contado)

    def _pagar(self, factura, contado):
        if factura.id == self.entidad:
            self.contado = contado
        super()._pagar(factura, contado)
        if (self.activa and factura.id == self.entidad and self.emitidos
                and self.emitidos[-1].tipo == "pago_informado"):
            self._priorizar(factura, self.reloj, contado)

    def _verificar_pago(self, factura, pagado_en, contado):
        if not factura.pagada:
            super()._verificar_pago(factura, pagado_en, contado)
