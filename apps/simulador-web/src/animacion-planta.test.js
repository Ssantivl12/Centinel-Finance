import test from "node:test";
import assert from "node:assert/strict";
import { Box3, Matrix4, Raycaster, Scene, Vector3 } from "three";
import { OBB } from "three/addons/math/OBB.js";
import { animarOperacion } from "./animacion-planta.js";
import { PUESTOS, planificarTrabajo, poseCamion, trabajoEnCurso } from "./movimiento.js";
import { armarPlanta, liberarPlanta } from "./planta.js";
import { MINUTO } from "./reproduccion.js";

const hora = 8 * 60 * MINUTO;
const hecho = (tipo, id, minuto = 0, zona = "A", datos = {}) => ({
  tipo, entidad_id: id, zona, tiempo: hora + minuto * MINUTO, datos,
});
const instante = (trabajo, fase) => trabajo.inicio + fase * (trabajo.fin - trabajo.inicio);

function escenaDePrueba(t) {
  const escena = new Scene();
  const original = globalThis.document;
  let planta;
  globalThis.document = { createElement: () => ({ getContext: () => ({ fillText() {} }) }) };
  try {
    planta = armarPlanta(escena);
  } finally {
    if (original === undefined) delete globalThis.document;
    else globalThis.document = original;
  }
  t.after(() => liberarPlanta(escena, planta.dinamica));
  return planta;
}

function dibujar(planta, plan, corte, tiempo = corte) {
  animarOperacion(planta, plan, corte, tiempo, tiempo / MINUTO, 1, 0, true, { situar() {}, aplicar() {} });
}

function verificarManos(operario, paquete, angulo) {
  for (const codo of operario.codos) {
    const mano = codo.children[1].getWorldPosition(new Vector3()).sub(paquete.position);
    const lado = mano.x * Math.cos(angulo) - mano.z * Math.sin(angulo);
    const frente = mano.x * Math.sin(angulo) + mano.z * Math.cos(angulo);
    assert.ok(Math.abs(Math.abs(lado) - .19) < .04);
    assert.ok(Math.abs(mano.y) < .03);
    assert.ok(Math.abs(frente) < .03);
  }
}

function separacionDelApoyo(paquete, superficies) {
  const { min, max } = new Box3().setFromObject(paquete, true);
  const rayo = new Raycaster(new Vector3(), new Vector3(0, -1, 0), 0, max.y - min.y + .08);
  let apoyo = -Infinity;
  for (const x of [.08, .30, .50, .70, .92]) {
    for (const z of [.08, .30, .50, .70, .92]) {
      rayo.ray.origin.set(min.x + (max.x - min.x) * x, max.y + .001, min.z + (max.z - min.z) * z);
      for (const { point } of rayo.intersectObjects(superficies)) apoyo = Math.max(apoyo, point.y);
    }
  }
  return min.y - apoyo;
}

test("las transferencias respetan el corte, los puestos y el turno de salida", () => {
  const recepcion = hecho("recepcion_registrada", "OC-1");
  const pedido = hecho("pedido_confirmado", "P-1", 0, "B");
  const despacho = hecho("pedido_despachado", "P-1", 1, "B");
  const otros = [hecho("pedido_despachado", "P-2", 1), hecho("recepcion_registrada", "OC-2", 1)];
  const plan = planificarTrabajo([recepcion, pedido, despacho, ...otros]);
  const recepciones = plan.camiones.recepcion_registrada;
  const despachos = plan.camiones.pedido_despachado;
  assert.equal(trabajoEnCurso(recepciones, hora - 1), null);
  assert.equal(trabajoEnCurso(recepciones, hora).hecho, recepcion);
  assert.equal(trabajoEnCurso(despachos, despacho.tiempo), null);
  assert.equal(trabajoEnCurso(despachos, despachos[0].inicio).hecho, despacho);
  const entrada = plan.cinta.find((t) => t.hecho === recepcion);
  const salida = plan.cinta.find((t) => t.hecho === pedido);
  assert.ok(entrada.inicio > recepciones[0].muelle);
  assert.ok(plan.montacargas.A[0].inicio >= entrada.fin);
  assert.ok(salida.inicio >= plan.montacargas.B[0].fin);
  assert.ok(plan.montacargas.planta[0].inicio >= salida.fin);
  assert.ok(despachos[0].salida >= plan.montacargas.planta[0].fin);
  const maniobras = [...recepciones, ...despachos].sort((a, b) => a.inicio - b.inicio);
  for (let i = 1; i < maniobras.length; i++) assert.ok(maniobras[i].inicio > maniobras[i - 1].fin);
  assert.equal(trabajoEnCurso(recepciones, recepciones[0].fin), null);
});

test("un camión descargado cierra antes de moverse y su caja queda entre ambas manos", (t) => {
  const planta = escenaDePrueba(t);
  const plan = planificarTrabajo([hecho("recepcion_registrada", "OC-1", 0, "A", { pendientes: 5 })]);
  const maniobra = plan.camiones.recepcion_registrada[0];
  const camion = planta.camiones.find(({ tipo }) => tipo === "recepcion_registrada");
  const { operario, paquete } = planta.descarga;
  dibujar(planta, plan, hora - 1, hora + MINUTO);
  assert.equal(paquete.visible, false);
  assert.equal(camion.objeto.visible, false);
  const enMuelle = (fase) => maniobra.muelle + fase * 36 * MINUTO;
  const carga = enMuelle(.22);
  dibujar(planta, plan, carga);
  verificarManos(operario, paquete, PUESTOS.descarga.angulo);
  assert.equal(camion.objeto.position.z, 6.9);
  assert.ok(camion.puertas[0].rotation.y > 1.9);
  assert.equal(camion.freno.visible, true);
  const instantanea = paquete.position.clone();
  for (let i = 23; i < 34; i++) {
    dibujar(planta, plan, enMuelle(i / 100));
    if (paquete.position.x > PUESTOS.descarga.x + .05) assert.ok(paquete.position.z + .16 < 4.49);
  }
  dibujar(planta, plan, enMuelle(.45));
  assert.ok(camion.puertas[0].rotation.y < 1.9);
  assert.equal(camion.objeto.position.z, 6.9);
  assert.equal(paquete.position.z, PUESTOS.mesaRecepcion.z);
  dibujar(planta, plan, (maniobra.salida + maniobra.fin) / 2);
  assert.equal(camion.puertas[0].rotation.y, 0);
  assert.ok(camion.objeto.position.z > 6.9);
  assert.ok(camion.ruedas[0].rotation.x > 0);
  assert.equal(camion.freno.visible, false);
  assert.equal(poseCamion(maniobra, maniobra.fin).avance, 1);
  dibujar(planta, plan, carga);
  assert.ok(instantanea.distanceTo(paquete.position) < .001);
});

test("la misma caja pasa de las manos a la cinta y a la mesa sin saltos", (t) => {
  const planta = escenaDePrueba(t);
  const plan = planificarTrabajo([hecho("pedido_confirmado", "P-1")]);
  const trabajo = plan.cinta[0];
  const { entrada, salida, paquete } = planta.cintas;
  dibujar(planta, plan, trabajo.inicio - 1);
  assert.equal(paquete.visible, false);
  assert.equal(entrada.codos[0].rotation.x, -.12);
  dibujar(planta, plan, instante(trabajo, .27 * .58));
  verificarManos(entrada, paquete, PUESTOS.entradaCinta.angulo);
  for (const fase of [.27, .75]) {
    dibujar(planta, plan, instante(trabajo, fase - .00001));
    const antes = paquete.position.clone();
    const orientacion = paquete.quaternion.clone();
    dibujar(planta, plan, instante(trabajo, fase + .00001));
    assert.ok(antes.distanceTo(paquete.position) < .001);
    assert.ok(orientacion.angleTo(paquete.quaternion) < .001);
  }
  dibujar(planta, plan, instante(trabajo, .75 + .25 * .58));
  verificarManos(salida, paquete, PUESTOS.mesaSalida.angulo);
  dibujar(planta, plan, instante(trabajo, .99));
  assert.equal(paquete.position.z, PUESTOS.mesaSalida.z);
});

test("la caja apoya en las dos mesas y en la cinta, incluso al pasar por el giro", (t) => {
  const planta = escenaDePrueba(t);
  const plan = planificarTrabajo([hecho("pedido_confirmado", "P-1")]);
  const trabajo = plan.cinta[0];
  const { paquete } = planta.cintas;
  const fases = [...Array.from({ length: 40 }, (_, i) => i / 40), .535, .545, .555, .565];
  for (const fase of fases) {
    dibujar(planta, plan, instante(trabajo, fase));
    const separacion = separacionDelApoyo(paquete, [planta.estatica]);
    assert.ok(separacion >= -.001, `La caja atraviesa el apoyo en la fase ${fase}.`);
    if (fase <= .10 || (fase >= .22 && fase <= .84) || fase >= .95) {
      assert.ok(separacion < .026, `La caja pierde el apoyo en la fase ${fase} (separación ${separacion}).`);
    }
  }
});

test("el cartón de recepción sale de la plataforma y se apoya sobre la mesa", (t) => {
  const planta = escenaDePrueba(t);
  const plan = planificarTrabajo([hecho("recepcion_registrada", "OC-1")]);
  const [maniobra] = plan.camiones.recepcion_registrada;
  const camion = planta.camiones.find(({ tipo }) => tipo === "recepcion_registrada");
  const { paquete } = planta.descarga;
  for (const fase of [.08, .22, .33]) {
    dibujar(planta, plan, maniobra.muelle + fase * 36 * MINUTO);
    const separacion = separacionDelApoyo(paquete, [camion.objeto, planta.estatica]);
    if (fase === .22) assert.ok(separacion >= -.001);
    else assert.ok(Math.abs(separacion) < .001);
  }
});

test("el montacargas entrega la paleta al apoyo y retrocede sin girar", (t) => {
  const planta = escenaDePrueba(t);
  const plan = planificarTrabajo([hecho("pedido_confirmado", "P-1")]);
  const trabajo = plan.montacargas.A[0];
  const { objeto, carga, horquillas, mercancia, ruedas } = planta.montacargas[0];
  dibujar(planta, plan, instante(trabajo, .12999));
  const origen = mercancia.position.clone();
  assert.equal(carga.visible, false);
  dibujar(planta, plan, instante(trabajo, .13001));
  assert.ok(origen.distanceTo(carga.getWorldPosition(new Vector3())) < .001);
  dibujar(planta, plan, instante(trabajo, .48));
  assert.ok(horquillas.position.y > .35);
  assert.equal(mercancia.visible, false);
  dibujar(planta, plan, instante(trabajo, .72999));
  const destino = carga.getWorldPosition(new Vector3());
  const avance = ruedas[0].rotation.x;
  const angulo = objeto.rotation.y;
  dibujar(planta, plan, instante(trabajo, .73001));
  assert.ok(destino.distanceTo(mercancia.position) < .001);
  dibujar(planta, plan, instante(trabajo, .91));
  assert.ok(ruedas[0].rotation.x < avance);
  assert.equal(objeto.rotation.y, angulo);
  assert.equal(carga.visible, false);
  assert.ok(destino.distanceTo(mercancia.position) < .001);
});

test("las ruedas, los apoyos y las horquillas sostienen sus cargas en las tres zonas", (t) => {
  const planta = escenaDePrueba(t);
  const plan = planificarTrabajo([hecho("pedido_confirmado", "P-A"), hecho("pedido_confirmado", "P-B", 1, "B")]);
  const limites = (objeto) => new Box3().setFromObject(objeto, true);
  function superficie(x, z) {
    const rayo = new Raycaster(new Vector3(x, .40, z), new Vector3(0, -1, 0));
    return rayo.intersectObject(planta.estatica)[0].point.y;
  }

  for (const { zona, ruedas, horquillas, carga, mercancia } of planta.montacargas) {
    const trabajo = plan.montacargas[zona][0];
    const palas = horquillas.children.filter((pieza) => pieza.isMesh && pieza.position.x !== 0);
    for (const fase of [.05, .91]) {
      dibujar(planta, plan, instante(trabajo, fase));
      for (const rueda of ruedas) {
        const { x, z } = rueda.getWorldPosition(new Vector3());
        assert.ok(Math.abs(limites(rueda).min.y - superficie(x, z)) < .01, zona);
      }
      const { x, z } = mercancia.position;
      const base = limites(mercancia).min.y;
      const piso = superficie(x, z);
      for (const lado of [-.30, .30]) {
        assert.ok(Math.abs(base - superficie(x, z + lado)) < .001, zona);
        const rayo = new Raycaster(new Vector3(x - .5, piso + .01, z + lado), new Vector3(1, 0, 0), 0, .3);
        assert.ok(rayo.intersectObject(planta.estatica).length > 0, zona);
      }
      for (const lado of [-.165, .165]) assert.ok(base - superficie(x, z + lado) > .15, zona);
    }

    dibujar(planta, plan, instante(trabajo, .05));
    const alturaAntes = limites(palas[0]).max.y;
    assert.ok(limites(mercancia.children[3]).min.y - alturaAntes > .02, zona);
    dibujar(planta, plan, instante(trabajo, .48));
    const tacos = carga.children.slice(0, 3).map(limites);
    const tablas = carga.children.slice(3, 6).map(limites);
    for (const pala of palas.map(limites)) {
      assert.ok(tacos.every((taco) => !pala.intersectsBox(taco)), zona);
      for (const tabla of tablas) {
        assert.ok(Math.abs(pala.max.y - tabla.min.y) < .001, zona);
        assert.ok(pala.min.x < tabla.max.x && pala.max.x > tabla.min.x, zona);
        assert.ok(pala.min.z < tabla.max.z && pala.max.z > tabla.min.z, zona);
      }
    }
    dibujar(planta, plan, instante(trabajo, .78));
    assert.ok(limites(mercancia.children[3]).min.y - limites(palas[0]).max.y > .02, zona);
  }
});

test("las rutas de camiones evitan las aceras y el carril contrario", (t) => {
  const planta = escenaDePrueba(t);
  const aceras = [
    new Box3(new Vector3(-56, 0, 11.38), new Vector3(16.2, 2, 12.60)),
    new Box3(new Vector3(21.10, 0, 11.38), new Vector3(56, 2, 12.60)),
  ];
  const giro = new Matrix4();
  for (const { rutas } of planta.camiones) {
    assert.ok(rutas.salida.getTangentAt(0).z > .99);
    assert.equal(rutas.salida.getPointAt(1).x, 54);
    for (const ruta of Object.values(rutas)) {
      const muestras = Math.ceil(ruta.getLength() / .15);
      let anterior = ruta.getTangentAt(0);
      for (let i = 0; i <= muestras; i++) {
        const punto = ruta.getPointAt(i / muestras);
        const direccion = ruta.getTangentAt(i / muestras);
        assert.ok(direccion.dot(anterior) > .98);
        assert.ok(punto.z + Math.abs(direccion.z) * 1.80 + Math.abs(direccion.x) * .83 < 15.92 - .55);
        const volumen = new OBB(new Vector3(), new Vector3(.83, 1, 1.80))
          .applyMatrix4(giro.makeRotationY(Math.atan2(direccion.x, direccion.z)).setPosition(punto));
        assert.ok(aceras.every((acera) => !volumen.intersectsBox3(acera)));
        anterior = direccion;
      }
    }
  }
});

test("los camiones llegan desde la calle y retroceden hasta su muelle sin cambiar de orientación", (t) => {
  const planta = escenaDePrueba(t);
  const plan = planificarTrabajo([hecho("recepcion_registrada", "OC-1"), hecho("pedido_despachado", "P-1")]);
  for (const { objeto, ruedas, puertas, rutas, tipo } of planta.camiones) {
    const trabajo = plan.camiones[tipo][0];
    dibujar(planta, plan, trabajo.inicio - 1, trabajo.inicio);
    assert.equal(objeto.visible, false);
    dibujar(planta, plan, trabajo.inicio);
    assert.equal(objeto.visible, true);
    assert.equal(objeto.position.x, -54);
    assert.equal(objeto.position.z, 13.65);
    for (const union of [trabajo.reversa, trabajo.muelle]) {
      dibujar(planta, plan, union - 1);
      const anterior = objeto.position.clone();
      const angulo = objeto.rotation.y;
      const giro = ruedas[0].rotation.x;
      dibujar(planta, plan, union + 1);
      assert.ok(objeto.position.distanceTo(anterior) < .001);
      assert.ok(Math.abs(objeto.rotation.y - angulo) < .001);
      assert.ok(Math.abs(ruedas[0].rotation.x - giro) < .005);
    }
    dibujar(planta, plan, trabajo.reversa);
    const giro = ruedas[0].rotation.x;
    dibujar(planta, plan, trabajo.muelle);
    assert.ok(ruedas[0].rotation.x < giro);
    assert.ok(objeto.position.distanceTo(rutas.salida.getPointAt(0)) < .001);
    assert.equal(puertas[0].rotation.y, 0);
  }
});

test("los operarios sin transferencias esperan en sus puestos durante el turno", (t) => {
  const planta = escenaDePrueba(t);
  const plan = planificarTrabajo([]);
  dibujar(planta, plan, hora);
  const posiciones = planta.operarios.map(({ actor }) => actor.position.clone());
  for (const minuto of [7, 18, 26, 37, 70]) {
    dibujar(planta, plan, hora + minuto * MINUTO);
    planta.operarios.forEach(({ actor, piernas }, i) => {
      assert.equal(actor.visible, true);
      assert.ok(actor.position.equals(posiciones[i]));
      assert.ok(piernas.every((pierna) => !pierna.rotation.x && !pierna.rotation.z));
    });
  }
});
