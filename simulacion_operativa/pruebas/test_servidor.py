from datetime import datetime
import unittest

from simulacion_operativa.servidor import preparar_reproduccion


def evento(tipo, entidad, hora, dia="23", **datos):
    return {
        "tipo": tipo, "entidad_id": entidad, "datos": datos,
        "disponible_en": f"2026-11-{dia}T{hora}:00-05:00",
    }


class ServidorTest(unittest.TestCase):
    def test_reconstruye_apertura_y_entrega_hechos_en_su_corte_de_disponibilidad(self):
        corte = datetime.fromisoformat("2026-11-23T00:00:00-05:00")
        hechos = [
            evento("inventario_apertura", "SKU:B", "08:11", "22", sku="SKU", bodega="B", disponible=8),
            evento("oc_emitida", "OC1", "15:30", "22", bodega="B"),
            evento("pedido_despachado", "PED1", "16:30", "22", bodega="B"),
            evento("pedido_entregado", "PED1", "08:45"),
            evento("recepcion_registrada", "OC1", "09:16", sku="SKU", bodega="B", disponible=21, pendientes=0),
            evento("corte_operativo", "dia-24", "00:00", "24"),
        ]
        resultado = preparar_reproduccion(hechos, corte, dias=1)
        self.assertEqual(resultado["estado_inicial"], {
            "stock": {"SKU:B": 8}, "transito": {"PED1": "B"}, "recepciones": {"OC1": "B"},
        })
        self.assertEqual([evento["entidad_id"] for evento in resultado["eventos"]], ["PED1", "OC1"])
        self.assertEqual(resultado["eventos"][0]["zona"], "B")

    def test_historial_de_solicitudes_solo_incluye_hechos_disponibles_antes_del_inicio(self):
        corte = datetime.fromisoformat("2026-11-23T00:00:00-05:00")
        hechos = [
            {**evento("solicitud_recibida", f"P{i}", f"0{i}:00", "22", cliente="C-03"),
             "ocurrio_en": f"2026-11-22T0{i}:00:00-05:00"}
            for i in range(7)
        ]
        tardio = {**evento("solicitud_recibida", "P7", "00:20", cliente="C-03"),
                  "ocurrio_en": "2026-11-22T23:57:00-05:00"}
        resultado = preparar_reproduccion([*hechos, tardio], corte, dias=1)
        self.assertEqual(resultado["historial_solicitudes"]["C-03"], [h["ocurrio_en"] for h in hechos[1:]])
        self.assertEqual([h["entidad_id"] for h in resultado["eventos"]], ["P7"])
