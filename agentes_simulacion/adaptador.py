"""Traduce un replay público a consultas por entidad y corte."""

from bisect import bisect_right
from collections import defaultdict
from datetime import datetime
from functools import cached_property
from hashlib import sha256
import json
from types import MappingProxyType

from .contratos import Caso, Consulta, Hecho


def revision_replay(datos):
    contenido = json.dumps(datos, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(contenido.encode("utf-8")).hexdigest()


class AdaptadorReproduccion:
    def __init__(self, datos, *, revision=None):
        self._datos = datos
        self._revision = revision

    @cached_property
    def revision(self):
        return self._revision or revision_replay(self._datos)

    @cached_property
    def historial(self):
        return {cliente: tuple(map(datetime.fromisoformat, fechas))
                for cliente, fechas in self._datos["historial_solicitudes"].items()}

    @cached_property
    def hechos(self):
        return tuple(
            Hecho(evento["id_evento"], evento["tipo"], evento["entidad_id"], evento["fuente"],
                  datetime.fromisoformat(evento["ocurrio_en"]), datetime.fromisoformat(evento["conocido_en"]),
                  datetime.fromisoformat(evento["disponible_en"]),
                  orden, MappingProxyType(evento["datos"]))
            for orden, evento in enumerate(self._datos["eventos"])
        )

    @cached_property
    def _indices(self):
        indices = defaultdict(list)
        pedidos_cliente = {}
        for hecho in self.hechos:
            tipo, datos = hecho.tipo, hecho.datos
            if tipo == "solicitud_recibida":
                pedidos_cliente[hecho.entidad] = datos.get("cliente")
            if tipo in {"cotizacion_enviada", "revision_resuelta", "cotizacion_aceptada",
                        "cotizacion_vencida", "pedido_confirmado", "confirmacion_pendiente", "ventana_vencida"}:
                indices[Consulta.PEDIDO, hecho.entidad].append(hecho)
            if tipo == "venta_facturada" and datos.get("pedido_id"):
                indices[Consulta.PEDIDO, datos["pedido_id"]].append(hecho)
            if tipo in {"factura_vencida", "tramo_mora_alcanzado", "pago_verificado"}:
                indices[Consulta.FINANZAS, datos.get("cliente")].append(hecho)
                indices[Consulta.FINANZAS, hecho.entidad].append(hecho)
            if tipo in {"bloqueo_despacho_aplicado", "bloqueo_despacho_levantado"}:
                indices[Consulta.FINANZAS, hecho.entidad].append(hecho)
            if tipo in {"confirmacion_pendiente", "pedido_confirmado", "ventana_vencida"}:
                cliente = pedidos_cliente.get(hecho.entidad)
                indices[Consulta.ABASTECIMIENTO, cliente].append(hecho)
                indices[Consulta.FINANZAS, cliente].append(hecho)
            if tipo in {"oc_emitida", "oc_vencida", "recepcion_registrada"}:
                indices[Consulta.ABASTECIMIENTO, hecho.entidad].append(hecho)
            if tipo in {"costo_actualizado", "lista_actualizada"}:
                indices[Consulta.COSTO_Y_LISTA, hecho.entidad].append(hecho)
        return indices

    def consultar(self, consulta: Consulta, caso: Caso):
        if consulta == Consulta.COSTO_Y_LISTA:
            entidad = caso.disparador.datos["sku"]
        else:
            entidad = caso.entidad
        hechos = self._indices.get((consulta, entidad), ())
        limite = bisect_right(hechos, caso.disparador.orden, key=lambda hecho: hecho.orden)
        hechos = hechos[:limite]
        if caso.flujo != "fuga":
            if consulta == Consulta.FINANZAS:
                hechos = [hecho for hecho in hechos if hecho.tipo not in {
                    "confirmacion_pendiente", "pedido_confirmado", "ventana_vencida",
                }]
            return tuple(hechos[-8:])

        # Por pedido interesa su último estado. Una confirmación posterior cierra el pendiente.
        tipos = {"confirmacion_pendiente", "pedido_confirmado", "ventana_vencida"}
        ultimos = {}
        motivo = "stock" if consulta == Consulta.ABASTECIMIENTO else "condicion_financiera"
        for hecho in hechos:
            if hecho.tipo in tipos:
                ultimos[hecho.entidad] = hecho
        vigentes = (hecho for hecho in ultimos.values()
                    if hecho.tipo == "confirmacion_pendiente" and hecho.datos.get("motivo") == motivo
                    and hecho.disponible >= caso.historial[-1])
        recientes = sorted(vigentes, key=lambda hecho: hecho.orden)[-4:]
        if consulta == Consulta.FINANZAS:
            bloqueo = next((hecho for hecho in reversed(hechos)
                            if hecho.tipo in {"bloqueo_despacho_aplicado", "bloqueo_despacho_levantado"}), None)
            if bloqueo and bloqueo.tipo == "bloqueo_despacho_aplicado":
                recientes.append(bloqueo)
        return tuple(sorted(recientes, key=lambda hecho: hecho.orden))
