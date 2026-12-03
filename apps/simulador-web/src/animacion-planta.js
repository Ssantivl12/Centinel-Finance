import * as T from "three";
import { CAJA_TRASPASO, CINTA, PALETA_MONTACARGAS, PISO_BODEGA, PUESTOS, faseDelTrabajo, pasoPorCinta, poseCamion, poseMontacargas, poseTraspaso, suavizar, trabajoEnCurso } from "./movimiento.js";

const { clamp, lerp } = T.MathUtils;
const SEMIALTURA_CAJA = CAJA_TRASPASO.alto / 2;
const ALCANCE = .29;
const VUELTA_COMPLETA = 2 * Math.PI;
const direccion = new T.Vector3();

const puntoCinta = (x, z) => new T.Vector3(x, CINTA.altura + SEMIALTURA_CAJA, z);
const giroCinta = new T.QuadraticBezierCurve3(
  puntoCinta(CINTA.giroX, PUESTOS.entradaCinta.z), puntoCinta(CINTA.ejeSalidaX, PUESTOS.entradaCinta.z),
  puntoCinta(CINTA.ejeSalidaX, CINTA.giroZ),
);
const desvioCinta = new T.QuadraticBezierCurve3(
  puntoCinta(CINTA.ejeSalidaX, CINTA.desvioZ), puntoCinta(CINTA.ejeSalidaX, PUESTOS.salidaCinta.z),
  puntoCinta(PUESTOS.salidaCinta.x, PUESTOS.salidaCinta.z),
);
const cinta = new T.CurvePath();
cinta.add(new T.LineCurve3(puntoCinta(PUESTOS.entradaCinta.x, PUESTOS.entradaCinta.z), giroCinta.v0));
cinta.add(giroCinta);
cinta.add(new T.LineCurve3(giroCinta.v2, desvioCinta.v0));
cinta.add(desvioCinta);

function mover(objeto, ruta, avance, sentido = 1) {
  ruta.getPointAt(avance, objeto.position);
  ruta.getTangentAt(avance, direccion);
  objeto.rotation.y = Math.atan2(sentido * direccion.x, sentido * direccion.z);
}

function rodar(ruedas, distancia, radio) {
  for (const rueda of ruedas) rueda.rotation.x = distancia / radio;
}

function posarOperario({ piernas, rodillas, brazos, codos }, distancia, amplitud, lateral = 0) {
  const paso = Math.sin(distancia * VUELTA_COMPLETA / .68) * amplitud;
  for (let i = 0; i < 2; i++) {
    const balanceo = i === 0 ? paso : -paso;
    piernas[i].rotation.x = balanceo * .46 * (1 - lateral);
    piernas[i].rotation.z = balanceo * .20 * lateral;
    rodillas[i].rotation.x = -Math.max(0, balanceo) * .43;
    brazos[i].rotation.x = -balanceo * .29;
    codos[i].rotation.x = -.12 - Math.abs(balanceo) * .34;
  }
}

function alcanzarCaja({ actor, torso, brazos, codos }, altura, distancia, contacto) {
  if (!contacto) return;
  // Ubica las manos en los costados de la caja con las longitudes reales de brazo y antebrazo.
  const brazo = .18;
  const antebrazo = .15;
  const alturaHombro = torso.position.y + brazos[0].position.y;
  const vertical = (altura - actor.position.y) / actor.scale.y - alturaHombro;
  const alcance = Math.hypot(distancia, vertical);
  const codo = Math.acos(clamp((alcance ** 2 - brazo ** 2 - antebrazo ** 2) / (2 * brazo * antebrazo), -1, 1));
  const hombro = Math.atan2(distancia, -vertical) - Math.atan2(antebrazo * Math.sin(codo), brazo + antebrazo * Math.cos(codo));
  for (let i = 0; i < 2; i++) {
    brazos[i].rotation.x = lerp(brazos[i].rotation.x, -hombro, contacto);
    codos[i].rotation.x = lerp(codos[i].rotation.x, -codo, contacto);
  }
}

function posicionarOperario(operario, x, z, angulo) {
  const pieZ = z - Math.cos(angulo) * ALCANCE;
  const umbral = suavizar(4.61, 4.74, pieZ) * (1 - suavizar(5.10, 5.23, pieZ));
  const piso = lerp(pieZ > 5.1 ? .065 : PISO_BODEGA, .1075, umbral);
  operario.actor.position.set(x - Math.sin(angulo) * ALCANCE, piso, pieZ);
  operario.actor.rotation.y = angulo;
}

function enEspera(operario, puesto, visible) {
  operario.actor.visible = visible;
  if (!visible) return;
  posicionarOperario(operario, puesto.x, puesto.z, puesto.angulo);
  posarOperario(operario, 0, 0);
}

function traspasar(operario, paquete, origen, destino, fase, movimiento, despejarMuelle = false) {
  const { avance, elevacion, operario: posicion, recorrido, contacto, paso } = poseTraspaso(fase);
  const ancho = destino.x - origen.x;
  const fondo = destino.z - origen.z;
  // En el muelle se retrocede entre las puertas abiertas antes de desplazarse hacia la mesa.
  const largo = despejarMuelle ? Math.abs(ancho) + Math.abs(fondo) : Math.hypot(ancho, fondo);
  const lateral = despejarMuelle ? suavizar(.44, .56, posicion)
    : Math.abs(ancho * Math.cos(origen.angulo) - fondo * Math.sin(origen.angulo)) / largo;
  const posicionX = despejarMuelle ? suavizar(.48, 1, posicion) : posicion;
  const posicionZ = despejarMuelle ? suavizar(0, .48, posicion) : posicion;
  const cargaX = despejarMuelle ? suavizar(.48, 1, avance) : avance;
  const cargaZ = despejarMuelle ? suavizar(0, .48, avance) : avance;
  const alturaDePaso = Math.max(origen.altura, destino.altura) + .018;
  const apoyo = lerp(origen.altura, destino.altura, avance);
  const altura = lerp(apoyo, alturaDePaso, elevacion) + SEMIALTURA_CAJA;
  posicionarOperario(operario, lerp(origen.x, destino.x, posicionX), lerp(origen.z, destino.z, posicionZ), origen.angulo);
  posarOperario(operario, recorrido * largo, movimiento ? paso : 0, lateral);
  alcanzarCaja(operario, altura, ALCANCE, contacto);
  paquete.position.set(lerp(origen.x, destino.x, cargaX), altura, lerp(origen.z, destino.z, cargaZ));
  paquete.rotation.y = origen.angulo;
  paquete.visible = true;
}

function moverPaleta({ objeto, ruedas, horquillas, carga, mercancia, baliza, puesto }, trabajo, tiempo, movimiento) {
  const fase = trabajo ? faseDelTrabajo(trabajo, tiempo) : 0;
  const pose = poseMontacargas(fase);
  const sentido = Math.sign(puesto.fin - puesto.inicio);
  const angulo = sentido * Math.PI / 2;
  objeto.position.set(lerp(puesto.inicio, puesto.fin, pose.posicion), PISO_BODEGA, puesto.z);
  objeto.rotation.y = angulo;
  horquillas.position.y = pose.altura;
  rodar(ruedas, pose.posicion * Math.abs(puesto.fin - puesto.inicio), .175);
  carga.visible = Boolean(trabajo) && pose.carga === "horquillas";
  mercancia.visible = Boolean(trabajo) && !carga.visible;
  if (mercancia.visible) {
    const apoyo = pose.carga === "origen" ? puesto.inicio : puesto.fin;
    mercancia.position.set(apoyo + sentido * PALETA_MONTACARGAS.alcance, PALETA_MONTACARGAS.alturaApoyo, puesto.z);
    mercancia.rotation.y = angulo;
  }
  baliza.visible = Boolean(trabajo) && (!movimiento || (fase * 30) % 1 < .58);
}

export function animarOperacion(planta, plan, corte, tiempo, minutos, turno, noche, movimiento, sombras) {
  const diaLaboral = turno > .25;
  for (const operario of planta.operarios) {
    enEspera(operario, operario.puesto, diaLaboral);
    if (diaLaboral) sombras.situar(operario.actor, .8, .83, operario.actor.position.y);
  }

  for (const montacargas of planta.montacargas) {
    moverPaleta(montacargas, trabajoEnCurso(plan.montacargas[montacargas.zona], corte), tiempo, movimiento);
    sombras.situar(montacargas.objeto, 1.55, 2.35, PISO_BODEGA);
  }

  let camionRecepcion;
  for (const vehiculo of planta.camiones) {
    const maniobra = trabajoEnCurso(plan.camiones[vehiculo.tipo], corte);
    vehiculo.objeto.visible = Boolean(maniobra);
    if (!maniobra) continue;
    const camion = poseCamion(maniobra, tiempo);
    if (camion.descarga !== null) camionRecepcion = camion;
    const { entrada, reversa } = vehiculo.rutas;
    const ruta = vehiculo.rutas[camion.tramo];
    const sentido = camion.tramo === "reversa" ? -1 : 1;
    const distanciaPrevia = camion.tramo === "entrada" ? 0 : entrada.getLength()
      - (camion.tramo === "salida" ? reversa.getLength() : 0);
    mover(vehiculo.objeto, ruta, camion.avance, sentido);
    rodar(vehiculo.ruedas, distanciaPrevia + sentido * camion.avance * ruta.getLength(), .34);
    vehiculo.puertas[0].rotation.y = camion.apertura * 1.91;
    vehiculo.puertas[1].rotation.y = -camion.apertura * 1.91;
    vehiculo.luces.visible = noche > .27;
    vehiculo.freno.visible = camion.quieto;
    sombras.situar(vehiculo.objeto, 2.3, 4.6, vehiculo.objeto.position.z > 12.62 ? .081 : .065);
  }

  const descargando = Boolean(camionRecepcion);
  const { operario, paquete } = planta.descarga;
  enEspera(operario, PUESTOS.mesaRecepcion, diaLaboral || descargando);
  paquete.visible = false;
  if (descargando) traspasar(operario, paquete, PUESTOS.descarga, PUESTOS.mesaRecepcion, camionRecepcion.descarga, movimiento, true);
  if (operario.actor.visible) sombras.situar(operario.actor, .8, .83, operario.actor.position.y);
  planta.muelle.visible = descargando && camionRecepcion.quieto;
  if (planta.muelle.visible) planta.muelle.material.color.set(camionRecepcion.parcial ? "#ffac52" : "#bde5a0");

  const clasificacion = trabajoEnCurso(plan.cinta, corte);
  const puestoEntrada = planta.cintas.entrada;
  const puestoSalida = planta.cintas.salida;
  const caja = planta.cintas.paquete;
  enEspera(puestoEntrada, PUESTOS.entradaCinta, diaLaboral || Boolean(clasificacion));
  enEspera(puestoSalida, PUESTOS.mesaSalida, diaLaboral || Boolean(clasificacion));
  caja.visible = Boolean(clasificacion);
  if (clasificacion) {
    const { tramo, avance } = pasoPorCinta(faseDelTrabajo(clasificacion, tiempo));
    if (tramo === "entrada") traspasar(puestoEntrada, caja, PUESTOS.mesaEntrada, PUESTOS.entradaCinta, avance, movimiento);
    else if (tramo === "salida") traspasar(puestoSalida, caja, PUESTOS.salidaCinta, PUESTOS.mesaSalida, avance, movimiento);
    else cinta.getPointAt(suavizar(0, 1, avance), caja.position);
    caja.rotation.y = PUESTOS.entradaCinta.angulo;
  }
  for (const encargado of [puestoEntrada, puestoSalida]) {
    if (encargado.actor.visible) sombras.situar(encargado.actor, .8, .83, encargado.actor.position.y);
  }

  planta.trafico.forEach(({ objeto, ruta, ruedas, luces }, i) => {
    const avance = (minutos / 72 + i * .5 + .24) % 1;
    mover(objeto, ruta, avance);
    rodar(ruedas, avance * ruta.getLength(), .22);
    luces.visible = noche > .27;
    sombras.situar(objeto, 1.56, 2.55, .081);
  });
  planta.actualizarActores();
  sombras.aplicar();
}
