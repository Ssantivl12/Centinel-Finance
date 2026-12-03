import test from "node:test";
import assert from "node:assert/strict";
import { agruparActividad, cambiosDeReproduccion, indiceHasta, observar, preparar, zonaDe } from "./reproduccion.js";
import { luzDelTurno, planificarTrabajo, poseCamion, trabajoEnCurso } from "./movimiento.js";
import { momentosDeCorrida } from "./momentos.js";

const BASE = "2026-11-23T";

function evento(tipo, entidad_id, minuto, datos = {}, zona = "A") {
  return {
    id_evento: `${entidad_id}:${tipo}`, tipo, entidad_id, zona, datos, fuente: "bodega",
    ocurrio_en: `${BASE}08:00:00-05:00`, conocido_en: `${BASE}08:01:00-05:00`,
    disponible_en: `${BASE}08:${minuto}:00-05:00`,
  };
}

test("el estado al corte usa la disponibilidad y conserva entregas y recepciones previas", () => {
  const corrida = preparar({
    inicio: `${BASE}00:00:00-05:00`, fin: "2026-11-24T00:00:00-05:00",
    estado_inicial: { stock: { "HOG-01:A": 32 }, transito: { P1: "A" }, recepciones: { OC1: "A" } },
    eventos: [
      evento("recepcion_registrada", "OC1", "05", { sku: "HOG-01", bodega: "A", disponible: 58, pendientes: 4 }),
      evento("pedido_confirmado", "P2", "05", { sku: "HOG-01", bodega: "B", disponible: 29 }, "B"),
      evento("pedido_entregado", "P1", "06", { a_tiempo: true }),
      evento("recepcion_registrada", "OC1", "09", { sku: "HOG-01", bodega: "A", disponible: 62, pendientes: 0 }),
    ],
  });
  const temprano = observar(corrida, indiceHasta(corrida.eventos, Date.parse(`${BASE}08:04:59-05:00`)));
  assert.deepEqual([temprano.cantidades.A, temprano.enTransito, temprano.enRecepcion], [32, 1, 1]);
  const parcial = indiceHasta(corrida.eventos, Date.parse(`${BASE}08:05:00-05:00`));
  assert.equal(parcial, 2);
  assert.deepEqual(observar(corrida, parcial).cantidades, { A: 58, B: 29 });
  assert.equal(observar(corrida, parcial).enRecepcion, 1);
  const completo = observar(corrida, corrida.eventos.length);
  assert.deepEqual([completo.cantidades.A, completo.enTransito, completo.enRecepcion, completo.metricas.puntuales], [62, 0, 0, 1]);
});

test("el camión inicia su recorrido con la disponibilidad del registro, incluso si queda saldo", () => {
  const corrida = preparar({
    inicio: `${BASE}00:00:00-05:00`, fin: "2026-11-24T00:00:00-05:00",
    estado_inicial: { stock: {}, transito: {}, recepciones: {} },
    eventos: [evento("oc_emitida", "OC1", "02"), evento("recepcion_registrada", "OC1", "20", { pendientes: 8 })],
  });
  const antes = Date.parse(`${BASE}08:19:59-05:00`);
  const recepcion = corrida.eventos[1];
  const { camiones: { recepcion_registrada: camiones } } = planificarTrabajo(corrida.eventos);
  const [camion] = camiones;
  assert.equal(trabajoEnCurso(camiones, antes), null);
  assert.equal(trabajoEnCurso(camiones, recepcion.tiempo).hecho, recepcion);
  assert.deepEqual(poseCamion(camion, recepcion.tiempo),
    { tramo: "entrada", avance: 0, quieto: false, apertura: 0, descarga: null, parcial: true });
  assert.ok(poseCamion(camion, (camion.salida + camion.fin) / 2).avance > 0);
  assert.equal(trabajoEnCurso(camiones, camion.fin), null);
  assert.equal(luzDelTurno(corrida.inicio, corrida.inicio).dia, 0);
  assert.equal(luzDelTurno(Date.parse(`${BASE}12:00:00-05:00`), corrida.inicio).dia, 1);
});

test("los momentos enlazan la factura con la cotización observada y distinguen una pausa de un incidente registrado", () => {
  const corte = { ...evento("corte_operativo", "23", "08"), disponible_en: `${BASE}00:20:00-05:00` };
  const oferta = { ...evento("cotizacion_enviada", "P1", "14", { descuento_pct: 18 }), fuente: "canal_externo" };
  const factura = evento("venta_facturada", "F1", "25", {
    pedido_id: "P1", cantidad: 3, sku: "HOG-01", descuento_pct: 18, neto_cop: 240, costo_unitario_cop: 90,
  });
  const corrida = preparar({
    inicio: `${BASE}00:00:00-05:00`, fin: "2026-11-24T00:00:00-05:00", estado_inicial: {},
    historial_solicitudes: { "C-03": [15, 17, 19].map((fecha) => `2026-11-${fecha}T08:00:00-05:00`), "C-04": [12, 14, 16, 18].map((fecha) => `2026-11-${fecha}T08:00:00-05:00`) },
    eventos: [corte, oferta, factura],
  });
  const momentos = momentosDeCorrida(corrida);
  assert.deepEqual(momentos.descuentos.map(({ evento }) => evento.entidad_id), ["P1", "F1"]);
  assert.equal(momentos["bajo-costo"][0].tiempo, Date.parse(factura.disponible_en));
  assert.equal(momentos.fuga.length, 1);
  assert.match(momentos.fuga[0].titulo, /C-04/);
  assert.equal(momentos.fuga[0].tiempo, Date.parse(corte.disponible_en));
  assert.equal(momentos.fuga[0].evento, null);
});

test("un mismo lote conserva el orden del tramo, bloqueo, verificación y levantamiento", () => {
  const corrida = preparar({
    inicio: `${BASE}00:00:00-05:00`, fin: "2026-11-24T00:00:00-05:00", estado_inicial: {},
    eventos: [
      evento("tramo_mora_alcanzado", "F1", "20", { cliente: "C-01", dias_mora: 61, saldo_cop: 220 }),
      evento("bloqueo_despacho_aplicado", "C-01", "20", { factura_id: "F1" }),
      evento("pago_verificado", "F1", "20", { cliente: "C-01", importe_cop: 220 }),
      evento("bloqueo_despacho_levantado", "C-01", "20"),
    ],
  });
  assert.deepEqual(momentosDeCorrida(corrida).mora.map(({ evento }) => evento.tipo), corrida.eventos.map(({ tipo }) => tipo));
});

test("una venta facturada bajo su costo aparece como incidencia del hecho observado", () => {
  const corrida = preparar({
    inicio: `${BASE}00:00:00-05:00`, fin: "2026-11-24T00:00:00-05:00",
    estado_inicial: { stock: {}, transito: {} },
    eventos: [evento("venta_facturada", "FAC1", "10", { neto_cop: 1_000, costo_unitario_cop: 600, cantidad: 2 })],
  });
  const resultado = observar(corrida, 1);
  assert.equal(resultado.metricas.incidencias, 1);
  assert.equal(resultado.actividad[0].titulo, "Venta bajo costo");
});

test("las bitácoras separan frentes, conservan las incidencias y respetan hora y día", () => {
  const corrida = preparar({
    inicio: `${BASE}00:00:00-05:00`, fin: "2026-11-25T00:00:00-05:00",
    estado_inicial: { stock: {}, transito: {} },
    eventos: [
      evento("solicitud_recibida", "P1", "04"),
      evento("confirmacion_pendiente", "P1", "07", { motivo: "stock" }),
      evento("confirmacion_pendiente", "P2", "08", { motivo: "condicion_financiera" }),
      evento("pedido_entregado", "P3", "09", { a_tiempo: false }),
      evento("recepcion_registrada", "OC1", "12", { pendientes: 0 }),
      { ...evento("pago_verificado", "F1", "13"), disponible_en: "2026-11-24T00:00:00-05:00" },
    ],
  });
  const corte = indiceHasta(corrida.eventos, Date.parse(`${BASE}08:11:00-05:00`));
  const primerDia = agruparActividad(observar(corrida, corte).actividad, corrida.inicio);
  assert.deepEqual(Object.fromEntries(Object.entries(primerDia.frentes).map(([frente, { eventos }]) => [frente, eventos.map((e) => e.entidad_id)])), {
    comercial: ["P1"], bodega: ["P1"], logistica: ["P3"], cartera: ["P2"],
  });
  assert.equal(primerDia.incidencias, 3);
  assert.deepEqual(primerDia.hechosConIncidencias.map((e) => e.entidad_id), ["P3", "P2", "P1"]);
  assert.equal(primerDia.frentes.comercial.incidencias, 0);
  assert.equal(zonaDe(primerDia.frentes.logistica.eventos[0]), "ruta");

  const completo = observar(corrida, corrida.eventos.length);
  assert.deepEqual(agruparActividad(completo.actividad, corrida.inicio).frentes.bodega.eventos.map((e) => e.entidad_id), ["OC1", "P1"]);
  const segundoDia = agruparActividad(completo.actividad, Date.parse("2026-11-24T00:00:00-05:00"));
  assert.equal(segundoDia.incidencias, 0);
  assert.deepEqual(segundoDia.frentes.cartera.eventos.map((e) => e.entidad_id), ["F1"]);
  assert.equal(segundoDia.frentes.bodega.eventos.length, 0);
  const soloDia = observar(corrida, corrida.eventos.length, Date.parse("2026-11-24T00:00:00-05:00"));
  assert.deepEqual(soloDia.actividad.map((e) => e.entidad_id), ["F1"]);
  assert.deepEqual(soloDia.metricas, completo.metricas);
  assert.deepEqual(agruparActividad(observar(corrida, corte, corrida.inicio).actividad, corrida.inicio), primerDia);
});

test("la reproducción cuenta solo las nuevas entradas y conserva avisos simultáneos por zona", () => {
  const corrida = preparar({
    inicio: `${BASE}00:00:00-05:00`, fin: "2026-11-24T00:00:00-05:00",
    eventos: [
      evento("solicitud_recibida", "anterior", "04"),
      evento("oc_emitida", "OC1", "05", {}, "B"),
      evento("pedido_despachado", "P1", "05"),
      evento("despacho_pendiente", "P2", "05"),
      evento("pedido_entregado", "P3", "05", { a_tiempo: true }),
      evento("pedido_despachado", "P4", "05"),
      evento("pago_verificado", "F1", "05", {}, null),
      evento("solicitud_recibida", "posterior", "06"),
    ],
  });
  const cambios = cambiosDeReproduccion(corrida.eventos, 1, 7);
  assert.deepEqual(cambios.entradas, { bodega: 1, logistica: 2, cartera: 1 });
  assert.deepEqual(cambios.zonas, { B: false, ruta: true, planta: false });
  assert.deepEqual([...cambios.incidencias], ["P2:despacho_pendiente"]);
});
