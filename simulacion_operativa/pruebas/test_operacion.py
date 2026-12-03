from collections import Counter
from datetime import date, datetime
import unittest

from simulacion_operativa.operacion import Configuracion, Operacion, TOPES


def simular(**opciones):
    operacion = Operacion(Configuracion(date(2026, 11, 23), **opciones), "prueba")
    return operacion, list(operacion.eventos())


class OperacionTest(unittest.TestCase):
    def test_campana_crece_y_mantiene_una_operacion_mayoritariamente_sana(self):
        habitual, normal = simular(semilla=7)
        campana, pico = simular(semilla=7, perfil="campana")

        def observados(operacion, eventos):
            return [evento for evento in eventos if datetime.fromisoformat(evento.conocido_en) >= operacion.inicio]

        def solicitudes(eventos):
            return sum(evento.tipo == "solicitud_recibida" for evento in eventos)

        normal = observados(habitual, normal)
        pico = observados(campana, pico)
        self.assertGreater(solicitudes(pico), solicitudes(normal))
        entregas = Counter(evento.datos["a_tiempo"] for evento in pico if evento.tipo == "pedido_entregado")
        self.assertGreater(entregas[True], 4 * entregas[False])
        self.assertGreater(entregas[False], 0)
        self.assertEqual(sum(evento.tipo == "corte_operativo" for evento in pico), 7)
        self.assertTrue(any(datetime.fromisoformat(e.conocido_en).hour < 7 for e in pico if e.tipo == "solicitud_recibida"))
        self.assertTrue(all(datetime.fromisoformat(e.conocido_en) < campana.fin for e in pico))
        self.assertGreater(campana.evaluacion()["pendientes"]["pedidos_comprometidos_sin_entrega"], 0)
        incidentes = campana.evaluacion()["incidentes"]
        self.assertEqual({i["tipo"] for i in incidentes}, {
            "erosion_margen", "mora_creciente", "quiebre_stock",
            "descuentos_fuera_politica", "fuga_cliente", "venta_bajo_costo",
        })
        self.assertTrue(all(i["aplicaciones"] for i in incidentes))
        self.assertTrue(any(
            e.tipo == "venta_facturada" and e.datos["neto_cop"] < e.datos["cantidad"] * e.datos["costo_unitario_cop"]
            for e in pico
        ))

    def test_estados_stock_y_pagos_coherentes_en_toda_la_corrida(self):
        _, eventos = simular(semilla=7, perfil="campana")
        pedidos = {}
        clientes = {}
        vigencias = {}
        autorizadas = set()
        facturas = {}
        pagados = set()
        ventas_contado = {}
        inventario = {}
        ordenes = {}
        ids = set()
        ultimo = eventos[0].conocido_en
        hubo_pago_tardio = False
        hubo_venta_externa = False
        for evento in eventos:
            tipo, entidad, datos = evento.tipo, evento.entidad_id, evento.datos
            self.assertNotIn(evento.id_evento, ids)
            ids.add(evento.id_evento)
            self.assertLessEqual(datetime.fromisoformat(ultimo), datetime.fromisoformat(evento.conocido_en))
            ultimo = evento.conocido_en
            self.assertLessEqual(datetime.fromisoformat(evento.ocurrio_en), datetime.fromisoformat(evento.conocido_en))
            if tipo == "solicitud_recibida":
                pedidos[entidad] = "solicitado"
                clientes[entidad] = datos["segmento"]
            elif tipo == "revision_resuelta" and datos["decision"] == "autorizar":
                autorizadas.add(entidad)
            elif tipo == "cotizacion_enviada":
                self.assertEqual(pedidos[entidad], "solicitado")
                pedidos[entidad] = "cotizado"
                vigencias[entidad] = datetime.fromisoformat(datos["vence_en"])
                normal, especial = TOPES[clientes[entidad]]
                if datos["descuento_pct"] > especial:
                    hubo_venta_externa = True
                    self.assertEqual(evento.fuente, "canal_externo")
                    self.assertIsNone(datos["autorizacion"])
                elif datos["descuento_pct"] > normal:
                    self.assertIn(entidad, autorizadas)
            elif tipo == "cotizacion_aceptada":
                self.assertEqual(pedidos[entidad], "cotizado")
                self.assertLess(datetime.fromisoformat(evento.conocido_en), vigencias[entidad])
                pedidos[entidad] = "aceptado"
            elif tipo == "pedido_confirmado":
                self.assertEqual(pedidos[entidad], "aceptado")
                pedidos[entidad] = "confirmado"
                clave = datos["sku"], datos["bodega"]
                inventario[clave] -= datos["cantidad"]
                self.assertEqual(inventario[clave], datos["disponible"])
                self.assertGreaterEqual(datos["disponible"], 0)
            elif tipo == "pedido_despachado":
                self.assertEqual(pedidos[entidad], "confirmado")
                if entidad in ventas_contado:
                    self.assertIn(ventas_contado[entidad], pagados)
                pedidos[entidad] = "despachado"
            elif tipo == "pedido_entregado":
                self.assertEqual(pedidos[entidad], "despachado")
                pedidos[entidad] = "entregado"
            elif tipo == "inventario_apertura":
                inventario[datos["sku"], datos["bodega"]] = datos["disponible"]
            elif tipo == "oc_emitida":
                ordenes[entidad] = datos["cantidad"]
            elif tipo == "recepcion_registrada":
                clave = datos["sku"], datos["bodega"]
                inventario[clave] += datos["cantidad"]
                ordenes[entidad] -= datos["cantidad"]
                self.assertEqual(inventario[clave], datos["disponible"])
                self.assertEqual(ordenes[entidad], datos["pendientes"])
                self.assertGreaterEqual(ordenes[entidad], 0)
            elif tipo == "venta_facturada":
                facturas[entidad] = datos["total_cop"]
                if datos["forma_pago"] == "contado":
                    ventas_contado[datos["pedido_id"]] = entidad
                else:
                    self.assertEqual(pedidos[datos["pedido_id"]], "despachado")
            elif tipo == "pago_verificado":
                self.assertNotIn(entidad, pagados)
                self.assertEqual(facturas[entidad], datos["importe_cop"])
                pagados.add(entidad)
                hubo_pago_tardio |= evento.ocurrio_en != evento.conocido_en
        self.assertTrue(hubo_pago_tardio and hubo_venta_externa)

    def test_semillas_duracion_e_intensidad_varian_sin_publicar_las_etiquetas(self):
        normal, hechos = simular(semilla=7)
        _, repetidos = simular(semilla=7)
        alterna, otros = simular(semilla=12)
        intensa, _ = simular(semilla=7, duracion=2, intensidad=2)
        limpia, _ = simular(semilla=7, incidentes=False)
        self.assertEqual(hechos, repetidos)
        self.assertNotEqual(hechos, otros)
        self.assertNotEqual(normal.evaluacion()["incidentes"], alterna.evaluacion()["incidentes"])
        for antes, despues in zip(normal.incidentes, intensa.incidentes, strict=True):
            self.assertEqual(antes.desde, despues.desde)
            self.assertEqual(antes.magnitud * 2, despues.magnitud)
            self.assertAlmostEqual((antes.hasta - antes.desde).total_seconds() * 2,
                                   (despues.hasta - despues.desde).total_seconds(), places=5)
        self.assertFalse(limpia.evaluacion()["incidentes"])
        self.assertTrue(all("semilla" not in hecho.datos and "incidente" not in hecho.datos for hecho in hechos))

    def test_mora_prolongada_sanea_antes_de_levantar_el_bloqueo(self):
        _, eventos = simular(dias=100, semilla=19, duracion=3, intensidad=3)
        tramos = {e.entidad_id: e for e in eventos if e.tipo == "tramo_mora_alcanzado" and e.datos["dias_mora"] == 61}
        pagos = {e.entidad_id: e for e in eventos if e.tipo == "pago_verificado"}
        bloqueos = {}
        levantamientos = 0
        for evento in eventos:
            cliente = evento.entidad_id
            if evento.tipo == "bloqueo_despacho_aplicado":
                self.assertNotIn(cliente, bloqueos)
                factura = evento.datos["factura_id"]
                self.assertEqual(tramos[factura].conocido_en, evento.conocido_en)
                bloqueos[cliente] = evento
            elif evento.tipo == "bloqueo_despacho_levantado":
                aplicado = bloqueos.pop(cliente)
                pago = pagos[aplicado.datos["factura_id"]]
                self.assertEqual(evento.fuente, "direccion_financiera")
                self.assertLess(aplicado.conocido_en, pago.conocido_en)
                self.assertLess(pago.conocido_en, evento.conocido_en)
                levantamientos += 1
        self.assertGreater(levantamientos, 0)
