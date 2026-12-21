"""Reconstruye incidencias a partir de los hechos públicos y su orden de entrega."""

from datetime import datetime


class Seguimiento:
    def __init__(self, inicio):
        self.inicio = inicio
        self.pendientes = {}
        self.cerrados = []

    def observar(self, evento, momento):
        tipo, entidad, datos = evento["tipo"], evento["entidad_id"], evento["datos"]

        def nuevo(clase, titulo):
            return {"id": f"{clase}:{evento['id_evento']}", "clase": clase, "entidad": entidad,
                    "titulo": titulo, "hitos": []}

        def abrir(clase, titulo, nota):
            clave = clase, entidad
            if clave not in self.pendientes:
                self.pendientes[clave] = nuevo(clase, titulo)
            self.pendientes[clave]["hitos"].append({"hecho": evento, "nota": nota})

        def registrar(clase, titulo, nota, estado):
            if momento >= self.inicio:
                self.cerrados.append({**nuevo(clase, titulo), "cierre": estado,
                                     "hitos": [{"hecho": evento, "nota": nota}]})

        def anotar(clase, nota, identidad=entidad):
            episodio = self.pendientes.get((clase, identidad))
            if episodio:
                episodio["hitos"].append({"hecho": evento, "nota": nota})

        def cerrar(clase, nota, estado="resuelta", identidad=entidad):
            episodio = self.pendientes.pop((clase, identidad), None)
            if episodio and momento >= self.inicio:
                episodio["hitos"].append({"hecho": evento, "nota": nota})
                episodio["cierre"] = estado
                self.cerrados.append(episodio)

        if tipo in ("factura_vencida", "tramo_mora_alcanzado"):
            nota = (f"{datos['dias_mora']} días de mora" if tipo == "tramo_mora_alcanzado"
                    else "La factura llegó al vencimiento con saldo")
            abrir("factura", "Factura vencida", nota)
        elif tipo == "pago_informado":
            anotar("factura", "El banco informó un pago. Falta verificarlo")
        elif tipo == "pago_verificado":
            if datos.get("saldo_cop") == 0:
                cerrar("factura", "Cartera verificó el pago y el saldo quedó en cero")
            else:
                anotar("factura", "Cartera verificó un pago. Falta confirmar el saldo en cero")
        elif tipo == "bloqueo_despacho_aplicado":
            abrir("bloqueo", "Bloqueo de despacho", "Cartera registró el bloqueo")
        elif tipo == "bloqueo_despacho_levantado":
            cerrar("bloqueo", "Dirección Financiera registró el levantamiento")
        elif tipo == "oc_vencida":
            abrir("reposicion", "Orden de compra con saldo pendiente", f"Venció con {datos['pendientes']} unidades pendientes")
        elif tipo == "recepcion_registrada":
            if datos["pendientes"] > 0:
                abrir("reposicion", "Orden de compra con saldo pendiente",
                      f"Bodega recibió {datos.get('cantidad', 0)} unidades. Quedan {datos['pendientes']} pendientes")
            elif datos["pendientes"] == 0:
                cerrar("reposicion", "Bodega recibió el saldo de la orden")
        elif tipo == "stock_bajo_umbral":
            abrir("stock", "Stock bajo", "La posición de inventario alcanzó el umbral")
        elif tipo == "confirmacion_pendiente":
            nota = ("Faltan unidades para confirmar el pedido" if datos.get("motivo") == "stock"
                    else "La condición financiera impide confirmar el pedido")
            abrir("pedido", "Pedido pendiente de confirmación", nota)
        elif tipo == "pedido_confirmado":
            cerrar("pedido", "Comercial confirmó el pedido")
        elif tipo == "ventana_vencida":
            nota = "La ventana venció sin confirmar el pedido"
            if ("pedido", entidad) in self.pendientes:
                cerrar("pedido", nota, "sin_resolver")
            else:
                registrar("pedido", "Pedido con ventana vencida", nota, "sin_resolver")
        elif tipo in ("despacho_pendiente", "entrega_atrasada"):
            nota = ("El despacho quedó pendiente por un bloqueo" if tipo == "despacho_pendiente"
                    else "El pedido superó el plazo de entrega")
            abrir("entrega", "Entrega pendiente", nota)
        elif tipo == "pedido_despachado":
            anotar("entrega", "El pedido salió a reparto")
        elif tipo == "pedido_entregado":
            a_tiempo = datos.get("a_tiempo", True)
            nota = ("Se registró la entrega" if a_tiempo else "Se registró la entrega con demora")
            if not a_tiempo and ("entrega", entidad) not in self.pendientes:
                registrar("entrega", "Entrega con demora", nota, "impacto")
            else:
                cerrar("entrega", nota)
        elif tipo == "cotizacion_enviada" and evento.get("fuente") == "canal_externo" and not datos.get("autorizacion"):
            abrir("oferta", "Cotización fuera de revisión", "El canal externo registró el envío sin autorización")
        elif tipo == "oferta_retirada":
            cerrar("oferta", "Comercial retiró la versión original. El envío irregular queda registrado")
        elif tipo in ("cotizacion_aceptada", "cotizacion_vencida"):
            oferta = self.pendientes.get(("oferta", entidad))
            if oferta and oferta["hitos"][0]["hecho"]["datos"].get("version") == datos.get("version"):
                if tipo == "cotizacion_aceptada":
                    anotar("oferta", "El cliente aceptó esta versión")
                else:
                    cerrar("oferta", "La oferta venció sin que se registre una corrección", "sin_resolver")
        elif tipo == "venta_facturada":
            if datos.get("pedido_id"):
                cerrar("oferta", "La oferta llegó a factura. El envío fuera de revisión queda registrado", "impacto", datos["pedido_id"])
            if datos["neto_cop"] < datos["costo_unitario_cop"] * datos["cantidad"]:
                registrar("perdida", "Venta bajo costo", "La pérdida quedó facturada y disponible para revisión", "impacto")

        if {"sku", "bodega", "disponible"} <= datos.keys():
            posicion = f"{datos['sku']}:{datos['bodega']}"
            episodio = self.pendientes.get(("stock", posicion))
            if episodio and datos["disponible"] > episodio["hitos"][0]["hecho"]["datos"]["umbral"]:
                cerrar("stock", "El stock disponible volvió a superar el umbral", identidad=posicion)

    def episodios(self):
        return [*self.cerrados, *self.pendientes.values()]


def hechos_visibles(episodio, corte):
    return [hito["hecho"] for hito in episodio["hitos"]
            if datetime.fromisoformat(hito["hecho"]["disponible_en"]) <= corte]
