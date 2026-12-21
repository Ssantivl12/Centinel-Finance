import unittest
from datetime import date, timedelta, datetime

from agentes_simulacion.adaptador import AdaptadorReproduccion, revision_replay
from agentes_simulacion.casos import detectar
from agentes_simulacion.servicio import investigar
from simulacion_operativa.decisiones import proyectar
from simulacion_operativa.intervencion import Intervencion
from simulacion_operativa.operacion import Configuracion
from simulacion_operativa.servidor import reproducir_directa


class EvolucionTest(unittest.TestCase):
    def simular(self, senal, accion, adversa=False, config=Configuracion(date(2026, 11, 23))):
        datos = reproducir_directa(config)
        fuente = AdaptadorReproduccion(datos)
        revision = fuente.revision
        caso = next(c for c in detectar(fuente) if c.senal == senal)
        investigacion = investigar(fuente, caso, "adaptativo")
        ruta = proyectar(caso, investigacion, "tension" if adversa else "base", [accion])
        rama = Intervencion(config, caso, ruta["historial"][0], adversa)
        eventos = [e for e in rama.eventos() if e.conocido_en >= datos["inicio"]]
        self.assertEqual(revision_replay(datos), revision)
        self.assertTrue(rama.activa)
        limite = caso.disparador.orden + 1
        self.assertEqual([vars(e) for e in eventos[:limite]],
                         [{k: v for k, v in e.items() if k not in {"zona", "disponible_en"}}
                          for e in datos["eventos"][:limite]])
        self.assertEqual(len(set(e.id_evento for e in eventos)), len(eventos))
        self.assertEqual([vars(e) | {"id_evento": None} for e in eventos
                          if e.tipo == "solicitud_recibida" and not e.datos.get("por_contacto")],
                         [{k: v for k, v in e.items() if k not in {"zona", "disponible_en"}} | {"id_evento": None}
                          for e in datos["eventos"] if e["tipo"] == "solicitud_recibida"])
        self.assertEqual(sum(e.tipo == "decision_registrada" for e in eventos), 1)
        self.assertTrue(all(v >= 0 for v in rama.stock.values()))
        return caso, eventos[limite:]

    def test_fuga_contacto_con_respuesta_o_sin_ella(self):
        for adversa in (True, False):
            caso, eventos = self.simular("silencio", "llamar", adversa)
            solicitudes = [e for e in eventos if e.datos.get("por_contacto")]
            self.assertEqual(len(solicitudes), int(not adversa))
            if solicitudes:
                self.assertEqual(solicitudes[0].datos["cliente"], caso.entidad)
                self.assertIn("pedido_entregado", [e.tipo for e in eventos if e.entidad_id == solicitudes[0].entidad_id])
            else:
                self.assertIn("sin_respuesta", [e.tipo for e in eventos])

    def test_descuento_aceptacion_nueva_y_rechazo(self):
        for accion, adversa, acepta in [("retirar", False, False), ("corregir", True, False),
                                        ("revisar", True, True), ("corregir", False, True)]:
            caso, eventos = self.simular("enviada", accion, adversa)
            pedido = [e for e in eventos if e.entidad_id == caso.entidad]
            self.assertEqual([e.datos["version"] for e in pedido if e.tipo == "cotizacion_aceptada"],
                             [2] if acepta else [])
            ventas = [e for e in eventos if e.datos.get("pedido_id") == caso.entidad]
            self.assertEqual(len(ventas), int(acepta))
            if acepta:
                oferta = next(e for e in pedido if e.tipo == "cotizacion_enviada")
                self.assertEqual(ventas[0].datos["descuento_pct"], oferta.datos["descuento_pct"])

    def test_mora_aviso_real_y_verificacion_unica(self):
        for adversa in (False, True):
            caso, eventos = self.simular("vencimiento", "prioridad", adversa)
            aviso, pago = [e for e in eventos if e.entidad_id == caso.entidad and e.tipo.startswith("pago_")]
            self.assertEqual(pago.ocurrio_en, aviso.conocido_en)
            self.assertEqual(datetime.fromisoformat(pago.conocido_en) - datetime.fromisoformat(aviso.conocido_en),
                             timedelta(minutes=75 if adversa else 15))

    def test_stock_regular_y_adelanto_sin_doble_recepcion(self):
        _, eventos = self.simular("orden_vencida", "acelerar")
        self.assertIn("adelanto_cancelado", [e.tipo for e in eventos])
        config = Configuracion(date(2026, 11, 23), dias=14, semilla=11, perfil="campana", intensidad=1.4)
        for adversa in (False, True):
            caso, eventos = self.simular("recepcion_parcial", "acelerar", adversa, config)
            entregas = [e.datos for e in eventos if e.entidad_id == caso.entidad and e.tipo == "recepcion_registrada"]
            saldo = caso.disparador.datos["pendientes"]
            self.assertEqual(sum(e["cantidad"] for e in entregas), saldo)
            self.assertEqual(entregas[0]["flete_cop"], 600 * (saldo // (2 if adversa else 1)))

    def test_margen_neto_y_volumen_en_ofertas_nuevas(self):
        for adversa in (False, True):
            caso, eventos = self.simular("costo_en_venta", "ahora", adversa)
            indice = next(i for i, e in enumerate(eventos) if e.tipo == "neto_aprobado")
            objetivo = eventos[indice].datos["objetivo"]
            previa = next(e for e in eventos[:indice] if e.tipo == "cotizacion_enviada")
            self.assertEqual(previa.conocido_en, eventos[indice].conocido_en)
            self.assertEqual(previa.datos["precio_unitario_cop"], previa.datos["lista_unitaria_cop"])
            ofertas = [e for e in eventos[indice + 1:] if e.tipo == "cotizacion_enviada"
                       and e.datos["sku"] == caso.disparador.datos["sku"]]
            self.assertTrue(ofertas)
            for oferta in ofertas:
                d = oferta.datos
                self.assertGreaterEqual(d["precio_unitario_cop"] * (100 - d["descuento_pct"]), objetivo * 100)
            self.assertEqual(any(e.tipo == "volumen_reducido" for e in eventos), adversa)

    def test_acuse_no_reescribe_factura(self):
        for accion, demora in (("ahora", 1), ("cierre", 8)):
            caso, eventos = self.simular("perdida", accion)
            acuse = next(e for e in eventos if e.tipo == "perdida_revisada")
            self.assertEqual(datetime.fromisoformat(acuse.conocido_en), caso.disparador.disponible + timedelta(hours=demora))
            self.assertFalse(any(e.tipo == "venta_facturada" and e.entidad_id == caso.entidad for e in eventos))

