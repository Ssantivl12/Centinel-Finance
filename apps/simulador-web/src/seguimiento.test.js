import assert from "node:assert/strict";
import { test } from "node:test";
import { prepararSeguimiento, seguimientoAlCorte } from "./seguimiento.js";

function hito(id, instante) {
  return { hecho: { id_evento: id, disponible_en: `2026-11-${instante}:00-05:00` } };
}

test("el arrastre continúa al día siguiente y el cierre solo aparece al quedar disponible", () => {
  const episodios = prepararSeguimiento([{
    id: "factura:F1", clase: "factura", entidad: "F1", titulo: "Factura vencida", cierre: "resuelta",
    hitos: [hito("mora", "22T08:50"), hito("pago-informado", "23T10:00"), hito("pago-verificado", "24T08:00")],
  }]);
  const alCorte = (fecha) => seguimientoAlCorte(episodios, Date.parse(fecha));
  const medianoche = alCorte("2026-11-24T00:00:00-05:00");
  assert.equal(medianoche.pendiente.length, 1);
  assert.equal(medianoche.pendiente[0].ultimo.hecho.id_evento, "pago-informado");
  assert.equal(medianoche.pendiente[0].hitos.length, 2);
  assert.equal(medianoche.resuelta.length, 0);

  const despues = alCorte("2026-11-24T08:00:00-05:00");
  assert.equal(despues.pendiente.length, 0);
  assert.equal(despues.resuelta[0].ultimo.hecho.id_evento, "pago-verificado");
  assert.deepEqual(alCorte("2026-11-24T00:00:00-05:00"), medianoche);
});

test("vencimientos e impactos se separan de los casos resueltos", () => {
  const episodios = prepararSeguimiento([
    { id: "p", cierre: "sin_resolver", hitos: [hito("pedido", "23T13:00"), hito("vencido", "24T13:00")] },
    { id: "v", cierre: "impacto", hitos: [hito("venta", "24T15:00")] },
  ]);
  const alCorte = seguimientoAlCorte(episodios, Date.parse("2026-11-24T23:00:00-05:00"));
  assert.deepEqual(alCorte.otros.map(({ estado }) => estado), ["impacto", "sin_resolver"]);
  assert.deepEqual(alCorte.resuelta, []);
});
