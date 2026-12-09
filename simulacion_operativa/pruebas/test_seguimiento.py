from datetime import datetime
import unittest

from simulacion_operativa.servidor import preparar_reproduccion
from simulacion_operativa.seguimiento import hechos_visibles


def hecho(id, tipo, entidad, disponible, *, fuente="operacion", ocurrido=None, **datos):
    instante = f"2026-11-{disponible}:00-05:00"
    return {"id_evento": id, "tipo": tipo, "entidad_id": entidad, "fuente": fuente, "datos": datos,
            "disponible_en": instante, "conocido_en": instante, "ocurrio_en": ocurrido or instante}


def corte(dia, hora="00:00"):
    return datetime.fromisoformat(f"2026-11-{dia}T{hora}:00-05:00")


class SeguimientoTest(unittest.TestCase):
    def test_arrastra_factura_y_bloqueo_y_los_resuelve_por_separado(self):
        hechos = [
            hecho("f", "factura_vencida", "FAC1", "22T17:00", saldo_cop=200),
            hecho("t", "tramo_mora_alcanzado", "FAC1", "23T00:05", dias_mora=61, saldo_cop=200),
            hecho("b", "bloqueo_despacho_aplicado", "C1", "23T00:10", factura_id="FAC1"),
            hecho("i", "pago_informado", "FAC1", "23T20:00"),
            hecho("p", "pago_verificado", "FAC1", "24T09:00", saldo_cop=0,
                  ocurrido="2026-11-23T20:00:00-05:00"),
            hecho("l", "bloqueo_despacho_levantado", "C1", "24T14:00"),
        ]
        episodios = {ep["clase"]: ep for ep in preparar_reproduccion(hechos, corte("23"), 2)["seguimiento"]}
        self.assertEqual(set(episodios), {"factura", "bloqueo"})
        factura = episodios["factura"]
        bloqueo = episodios["bloqueo"]
        self.assertEqual([h["id_evento"] for h in hechos_visibles(factura, corte("24"))], ["f", "t", "i"])
        self.assertEqual([h["id_evento"] for h in hechos_visibles(bloqueo, corte("24", "10:00"))], ["b"])
        self.assertEqual(factura["hitos"][-1]["hecho"]["id_evento"], "p")
        self.assertEqual(bloqueo["hitos"][-1]["hecho"]["id_evento"], "l")
        self.assertEqual((factura["cierre"], bloqueo["cierre"]), ("resuelta", "resuelta"))

    def test_reintentos_y_recepciones_parciales_no_duplican_o_cierran_antes_de_tiempo(self):
        hechos = [
            hecho("a", "oc_vencida", "OC1", "23T08:00", pendientes=35),
            hecho("p1", "confirmacion_pendiente", "PED1", "23T08:15", motivo="stock"),
            hecho("p2", "confirmacion_pendiente", "PED1", "24T08:15", motivo="stock"),
            hecho("b", "recepcion_registrada", "OC1", "24T08:20", cantidad=20, pendientes=15),
            hecho("c", "recepcion_registrada", "OC2", "24T08:40", cantidad=40, pendientes=0),
            hecho("d", "recepcion_registrada", "OC1", "25T09:00", cantidad=15, pendientes=0),
        ]
        resultado = preparar_reproduccion(hechos, corte("23"), 3)["seguimiento"]
        self.assertEqual(len(resultado), 2)
        reposicion, pedido = resultado
        self.assertEqual(reposicion["cierre"], "resuelta")
        self.assertEqual([h["hecho"]["id_evento"] for h in reposicion["hitos"]], ["a", "b", "d"])
        self.assertNotIn("cierre", pedido)
        self.assertEqual([h["hecho"]["id_evento"] for h in pedido["hitos"]], ["p1", "p2"])

    def test_ventana_vencida_e_impacto_facturado_quedan_como_otros_cierres(self):
        hechos = [
            hecho("z", "solicitud_recibida", "PED1", "22T17:00", cliente="C1"),
            hecho("a", "cotizacion_enviada", "PED1", "23T08:00", fuente="canal_externo", version=1),
            hecho("b", "cotizacion_aceptada", "PED1", "23T08:35", version=1),
            hecho("c", "venta_facturada", "FAC1", "24T08:35", pedido_id="PED1", neto_cop=95,
                  cantidad=1, costo_unitario_cop=100),
            hecho("d", "confirmacion_pendiente", "PED2", "24T14:00", motivo="condicion_financiera"),
            hecho("e", "ventana_vencida", "PED2", "24T18:00"),
        ]
        datos = preparar_reproduccion(hechos, corte("23"), 2)
        clases = {ep["clase"]: ep["cierre"] for ep in datos["seguimiento"]}
        self.assertEqual(clases, {"oferta": "impacto", "perdida": "impacto", "pedido": "sin_resolver"})
        self.assertEqual([h["id_evento"] for h in datos["eventos"]], ["a", "b", "c", "d", "e"])

    def test_incidentes_saldados_antes_del_periodo_no_cuentan(self):
        hechos = [
            hecho("a", "factura_vencida", "FAC1", "21T09:00"),
            hecho("b", "pago_verificado", "FAC1", "22T11:00", saldo_cop=0),
            hecho("c", "oc_vencida", "OC1", "22T12:00", pendientes=10),
        ]
        episodios = preparar_reproduccion(hechos, corte("23"), 2)["seguimiento"]
        self.assertEqual([(ep["clase"], ep["entidad"]) for ep in episodios], [("reposicion", "OC1")])
