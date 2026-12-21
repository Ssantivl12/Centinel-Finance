import test from "node:test";
import assert from "node:assert/strict";
import { balance, diferencia, seguir } from "./comparacion.js";

test("el saldo de una recepción parcial ya descuenta el primer lote", () => {
  const eventos = [
    { tipo: "recepcion_registrada", datos: { cantidad: 4, pendientes: 91 } },
    { tipo: "recepcion_registrada", datos: { cantidad: 45, pendientes: 46, flete_cop: 27000 } },
  ];
  assert.equal(balance("stock", eventos.slice(0, 1))[2], 91);
  assert.equal(balance("stock", eventos)[2], 46);
  assert.match(balance("stock", eventos)[1], /27.000/);
});

test("se comparan tiempos de conciliación aunque ambos saldos terminen en cero", () => {
  const inicio = { tiempo: 0, valor: 350 };
  const series = [[inicio, { tiempo: 4500000, valor: 0 }], [inicio, { tiempo: 900000, valor: 0 }]];
  assert.match(diferencia("mora", series, true), /1 h 0 min antes/);
  assert.equal(balance("mora", [{ datos: { saldo_cop: 350 } }, { tipo: "pago_informado" }])[2], 350);
  assert.match(diferencia("mora", [[], []], false), /Historia común/);
});

test("al medir margen se excluyen la factura de origen y otros productos", () => {
  const venta = (sku, id, orden) => ({ tipo: "venta_facturada", entidad_id: id, id_evento: id, orden,
    datos: { sku, neto_cop: 50, cantidad: 2, costo_unitario_cop: 30, pedido_id: "P" + id } });
  const eventos = [venta("A", "F1", 0), venta("B", "F2", 1), venta("A", "F3", 2)];
  const hitos = seguir({ eventos }, { flujo: "margen", entidad: "F1", hecho_id: "F1" });
  assert.deepEqual(hitos.map(h => h.entidad_id), ["F1", "F3"]);
  assert.equal(balance("margen", hitos)[2], -10);
});

