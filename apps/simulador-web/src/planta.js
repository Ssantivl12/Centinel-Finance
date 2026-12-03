import * as T from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import { CAJA_TRASPASO, CINTA, PALETA_MONTACARGAS, PISO_BODEGA, PUESTOS, PUESTOS_MONTACARGAS } from "./movimiento.js";
import { LUMINARIAS } from "./iluminacion.js";

const PALETA = {
  azul: "#698ca3", blanco: "#dcded2", carbon: "#273430", concreto: "#adb0a1",
  crema: "#e0cfac", dorado: "#f1b64b", gris: "#67736b", hierro: "#475851",
  lima: "#d4ef76", madera: "#866747", naranja: "#e48343", negro: "#202824",
  piel: "#c88b61", plata: "#a4bab1", rojo: "#b85f4d", turquesa: "#447e7d",
  verde: "#596e4e", vidrio: "#779ca1",
};
const geometriaCaja = new T.BoxGeometry(1, 1, 1);
const casco = new T.SphereGeometry(0.178, 5, 3, 0, Math.PI * 2, 0, Math.PI / 2);
const cara = new T.IcosahedronGeometry(0.163, 0);
const chaleco = new T.CylinderGeometry(0.23, 0.17, 0.47, 4);
const cascoConductor = new T.IcosahedronGeometry(0.14, 0);
const formasCompartidas = new Set([geometriaCaja, casco, cara, chaleco, cascoConductor]);
const cilindros = new Map();
const cacheMaterial = new Map();

function material(color) {
  const codigo = PALETA[color] || color;
  if (!cacheMaterial.has(codigo)) {
    cacheMaterial.set(codigo, new T.MeshLambertMaterial({ color: codigo }));
  }
  return cacheMaterial.get(codigo);
}

function malla(padre, geometria, color, x, y, z, sombra = true) {
  const objeto = new T.Mesh(geometria, material(color));
  objeto.position.set(x, y, z);
  objeto.castShadow = sombra;
  objeto.receiveShadow = true;
  padre.add(objeto);
  return objeto;
}

function caja(padre, ancho, alto, largo, color, x, y, z, sombra = true) {
  const objeto = malla(padre, geometriaCaja, color, x, y, z, sombra);
  objeto.scale.set(ancho, alto, largo);
  return objeto;
}

function cilindro(padre, radio, altura, color, x, y, z, lados = 8) {
  if (!cilindros.has(lados)) {
    const forma = new T.CylinderGeometry(1, 1, 1, lados);
    cilindros.set(lados, forma);
    formasCompartidas.add(forma);
  }
  const objeto = malla(padre, cilindros.get(lados), color, x, y, z);
  objeto.scale.set(radio, altura, radio);
  return objeto;
}

function grupo(padre, x = 0, y = 0, z = 0) {
  const nodo = new T.Group();
  nodo.position.set(x, y, z);
  padre.add(nodo);
  return nodo;
}

function texto(padre, frase, x, y, z, ancho, color = "#f4f1df", piso = false) {
  const lienzo = document.createElement("canvas");
  lienzo.width = 512;
  lienzo.height = 96;
  const ctx = lienzo.getContext("2d");
  ctx.font = "700 65px Arial";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillStyle = color;
  ctx.fillText(frase, 256, 51, 496);
  const textura = new T.CanvasTexture(lienzo);
  textura.colorSpace = T.SRGBColorSpace;
  const letrero = new T.Mesh(
    new T.PlaneGeometry(ancho, ancho * 96 / 512),
    new T.MeshBasicMaterial({ map: textura, transparent: true, depthWrite: false }),
  );
  letrero.position.set(x, y, z);
  if (piso) letrero.rotation.x = -Math.PI / 2;
  padre.add(letrero);
}

function peligro(padre, x, z, ancho, giro = 0) {
  const marca = grupo(padre, x, 0.105, z);
  marca.rotation.y = giro;
  caja(marca, ancho, 0.011, 0.46, "dorado", 0, 0, 0, false);
  for (let i = -ancho / 2 + 0.18; i < ancho / 2 - 0.12; i += 0.42) {
    caja(marca, 0.15, 0.012, 0.46, "carbon", i, 0.012, 0, false).rotation.y = 0.38;
  }
}

const ALTURA_TACOS_PALETA = .13;

function pallet(padre, x, y, z, nivel = 1, color = "crema") {
  const carga = grupo(padre, x, y, z);
  for (const base of [-0.44, 0, 0.44]) {
    caja(carga, 0.19, ALTURA_TACOS_PALETA, 1.05, "madera", base, ALTURA_TACOS_PALETA / 2, 0);
  }
  for (const tabla of [-0.36, 0, 0.36]) {
    caja(carga, 1.2, 0.08, 0.22, "madera", 0, ALTURA_TACOS_PALETA + .04, tabla);
  }
  for (let altura = 0; altura < nivel; altura++) {
    for (const lado of [-0.28, 0.28]) {
      caja(carga, 0.53, 0.36, 0.89, color, lado, 0.39 + altura * 0.37, 0);
      caja(carga, 0.1, 0.365, 0.9, "blanco", lado, 0.39 + altura * 0.37, 0, false);
    }
  }
  return carga;
}

function estanteria(padre, x, z, filas, variante) {
  const rack = grupo(padre, x, 0, z);
  for (let i = 0; i <= filas; i++) {
    for (const lado of [-0.69, 0.69]) {
      caja(rack, 0.13, 2.66, 0.13, "turquesa", i * 1.62, 1.34, lado);
      caja(rack, 0.22, 0.16, 0.22, "dorado", i * 1.62, 0.11, lado);
    }
  }
  for (const altura of [0.35, 1.37, 2.40]) {
    caja(rack, filas * 1.62, 0.07, 1.31, "hierro", filas * 0.81, altura - 0.02, 0);
    for (const lado of [-0.63, 0.63]) {
      caja(rack, filas * 1.62, 0.10, 0.11, "naranja", filas * 0.81, altura, lado);
    }
    for (let i = 0; i < filas; i++) {
      if ((i + Math.round(altura) + variante) % 5 !== 4) {
        const color = ["crema", "crema", "verde", "azul"][(i + variante) % 4];
        pallet(rack, 0.8 + i * 1.62, altura + .015, 0, i % 3 === 0 ? 2 : 1, color);
      }
    }
  }
}

function cinta(padre, x, z, largo, giro, acceso) {
  const nodo = grupo(padre, x, 0, z);
  nodo.rotation.y = giro;
  caja(nodo, largo, .21, CINTA.ancho, "negro", 0, CINTA.altura - .192, 0);
  for (const lado of [-0.62, 0.62]) {
    const inicio = -largo / 2 + (acceso.lado === lado ? acceso.inicio ?? 0 : 0);
    const fin = largo / 2 - (acceso.lado === lado ? acceso.fin ?? 0 : 0);
    caja(nodo, fin - inicio, .19, .13, "dorado", (inicio + fin) / 2, CINTA.altura - .095, lado);
    for (let i = -largo / 2 + 0.38; i < largo / 2; i += 2) {
      caja(nodo, 0.14, 0.82, 0.14, "hierro", i, 0.45, lado);
    }
  }
  for (let x = -largo / 2 + .12, i = 0; x < largo / 2 - .04; x += .22, i++) {
    cilindro(nodo, .075, 1.05, i % 2 ? "gris" : "plata", x, CINTA.altura - .075, 0, 6).rotation.x = Math.PI / 2;
  }
}

function clasificador(padre) {
  const { altura, ancho, inicioX, giroX, giroZ, ejeSalidaX, desvioZ } = CINTA;
  const ejeEntradaZ = PUESTOS.entradaCinta.z;
  const finZ = PUESTOS.salidaCinta.z + CAJA_TRASPASO.ancho / 2;
  cinta(padre, (inicioX + giroX) / 2, ejeEntradaZ, giroX - inicioX, 0, { lado: .62, inicio: .42 });
  cinta(padre, ejeSalidaX, (giroZ + finZ) / 2, finZ - giroZ, -Math.PI / 2,
    { lado: -.62, fin: finZ - desvioZ + .30 });

  const este = ejeSalidaX + ancho / 2;
  const norte = ejeEntradaZ - ancho / 2;
  caja(padre, este - giroX, .21, giroZ - norte, "gris", (giroX + este) / 2, altura - .105, (giroZ + norte) / 2);
  for (const x of [giroX + .15, este - .15]) {
    for (const z of [norte + .15, giroZ - .15]) pataDelPuesto(padre, x, z, altura - .21, .11);
  }
}

function mesa(padre, x, z, conCaja = true, altura = 1.035) {
  caja(padre, 2.2, .13, 1.15, "turquesa", x, altura - .065, z);
  for (const dx of [-0.91, 0.91]) {
    for (const dz of [-0.42, 0.42]) pataDelPuesto(padre, x + dx, z + dz, altura - .13, .12);
  }
  caja(padre, 0.32, 0.08, 0.36, "negro", x - 0.73, 1.07, z - 0.1);
  caja(padre, 0.07, 0.29, 0.08, "negro", x - 0.73, 1.24, z - 0.12);
  caja(padre, 0.53, 0.35, 0.11, "negro", x - 0.73, 1.51, z - 0.12);
  caja(padre, 0.43, 0.25, 0.011, "vidrio", x - 0.73, 1.51, z - 0.055);
  if (conCaja) caja(padre, .61, .44, .53, "crema", x + .51, altura + .22, z + .075);
}

function pataDelPuesto(padre, x, z, techo, ancho) {
  caja(padre, ancho, techo - PISO_BODEGA, ancho, "hierro", x, (PISO_BODEGA + techo) / 2, z);
}

function mesaDeTraspaso(padre, puesto) {
  const { altura, angulo } = puesto;
  const x = puesto.x + .18 * Math.sin(angulo);
  const z = puesto.z + .18 * Math.cos(angulo);
  caja(padre, .70, .08, .64, "turquesa", x, altura - .04, z);
  for (const dx of [-.27, .27]) {
    for (const dz of [-.24, .24]) pataDelPuesto(padre, x + dx, z + dz, altura - .08, .07);
  }
}

function apoyoDePaleta(padre, x, z) {
  const { alturaApoyo, escala } = PALETA_MONTACARGAS;
  for (const lado of [-.44, .44]) {
    caja(padre, .66, alturaApoyo - PISO_BODEGA, .08, "hierro", x, (alturaApoyo + PISO_BODEGA) / 2, z + lado * escala);
  }
}

function paqueteDeTrabajo(padre, color) {
  const paquete = grupo(padre);
  const { ancho, alto, fondo } = CAJA_TRASPASO;
  caja(paquete, ancho, alto, fondo, color, 0, 0, 0);
  caja(paquete, .083, alto + .001, fondo + .004, "blanco", 0, .0005, 0, false);
  paquete.visible = false;
  return paquete;
}

function placa(padre, nombre, x, z) {
  const panel = grupo(padre, x, 2.36, z);
  caja(panel, 3.45, 0.66, 0.18, "hierro", 0, 0, 0);
  texto(panel, nombre, 0, 0, 0.10, 2.87);
}

function fachada(padre, techoRecepcion) {
  caja(padre, 32.5, 0.60, 28.4, "hierro", 0, -0.35, 3.1);
  caja(padre, 32.2, 0.11, 28.1, "concreto", 0, PISO_BODEGA - .055, 3.1);
  caja(padre, 31.8, 0.02, 6.36, "#55605a", 0, 0.055, 8.12, false);
  caja(padre, 31.65, 0.065, 0.36, "plata", 0, 0.075, 4.92);
  caja(padre, 32, 3.02, 0.23, "blanco", 0, 1.505, -10.7);
  caja(padre, 0.23, 2.72, 10.1, "blanco", -15.87, 1.36, -5.75);
  caja(padre, 0.21, 1.72, 5.2, "blanco", 15.85, 0.87, -8.0);
  caja(padre, 32, 0.48, 0.31, "turquesa", 0, 0.34, -10.55);
  caja(padre, 31.8, 0.12, 0.47, "hierro", 0, 3.05, -10.62);
  for (const x of [-13.1, -8.8, -4.5, -0.2, 4.1, 8.4, 12.7]) {
    caja(padre, 2.93, 0.65, 0.092, "hierro", x, 1.98, -10.56);
    for (const dx of [-0.96, 0, 0.96]) {
      caja(padre, 0.88, 0.50, 0.105, "vidrio", x + dx, 1.98, -10.50);
    }
    caja(padre, 0.24, 3.04, 0.34, "plata", x + 1.88, 1.53, -10.5);
  }
  for (const x of [-13, -6.9, 0, 6.9, 13]) {
    caja(padre, 0.17, 3.66, 0.20, "hierro", x, 1.83, -7.67);
    caja(padre, 0.17, 0.19, 3.18, "hierro", x, 3.65, -9.17);
    caja(padre, 2.55, 0.11, 0.22, "blanco", x, 3.55, -8.55);
    caja(padre, 0.31, 0.37, 0.32, "dorado", x, 0.24, -7.67);
  }
  for (const x of [-10.8, -0.1, 10.6]) {
    placa(padre, x < -1 ? "BODEGA A" : x > 1 ? "BODEGA B" : "CLASIFICACIÓN", x, -10.33);
  }
  for (const x of [-12.4, 12.5]) {
    const cubierta = x < 0 ? techoRecepcion : padre;
    caja(cubierta, 3.35, 0.24, 2.35, "hierro", x, 3.12, 4.62);
    caja(cubierta, 3.48, 0.12, 2.48, "turquesa", x, 3.27, 4.62);
    for (const dx of [-1.53, 1.53]) {
      caja(padre, 0.18, 3.06, 0.19, "hierro", x + dx, 1.53, 4.02);
      caja(padre, 0.25, 0.42, 0.25, "dorado", x + dx, 0.22, 4.02);
    }
    texto(cubierta, x < 0 ? "RECEPCIÓN" : "DESPACHO", x, 3.09, 5.81, 2.65);
    peligro(padre, x, 5.07, 3.38);
  }
  for (let x = -14.3; x <= 14.3; x += 2.7) {
    caja(padre, 1.44, 0.014, 0.08, "crema", x, 0.091, 14.84, false);
    caja(padre, 1.13, 0.014, 0.073, "crema", x, 0.073, 9.91, false);
  }
  for (const x of [-11.1, -5.1, 5.1, 11.1]) {
    for (const lado of [-2.72, 2.72]) caja(padre, 0.072, 0.01, 2.5, "crema", x + lado, 0.075, 6.97, false);
    for (const lado of [-1.25, 1.25]) caja(padre, 5.45, 0.01, 0.065, "crema", x, 0.075, 6.97 + lado, false);
  }
  for (const x of [-13.55, -8.3, -2.2, 2.2, 8.3, 13.55]) {
    caja(padre, 0.14, 0.54, 0.14, "dorado", x, 0.44, 11.93);
    caja(padre, 0.15, 0.075, 0.15, "hierro", x, 0.53, 11.93);
  }
  for (const x of [-14.75, 0, 14.75]) {
    caja(padre, 0.1, 2.39, 0.1, "hierro", x, 1.34, 12.04);
    caja(padre, 0.1, 0.08, 0.66, "hierro", x, 2.55, 12.27);
    caja(padre, 0.28, 0.1, 0.38, "blanco", x, 2.49, 12.48);
  }
  for (const x of [-6.7, 6.6]) {
    caja(padre, 0.10, 0.013, 14.5, "crema", x, 0.091, -2.78, false);
  }
  for (let i = 0; i < 7; i++) {
    caja(padre, 0.12, 0.015, 1.82, "blanco", -0.88 + i * 0.28, 0.077, 9.4, false);
  }
  for (const x of [-6.2, 5.5]) {
    caja(padre, 0.15, 0.015, 4.14, "crema", x, 0.1, 14.86, false);
  }
  texto(padre, "PATIO DE CAMIONES", -9.7, 0.09, 8.76, 5, "#f1eaca", true);
  texto(padre, "CIRCULACIÓN INTERNA", 8.8, 0.09, 8.76, 5.3, "#f1eaca", true);
  texto(padre, "CALLE", 11.2, 0.11, 15.76, 3.0, "#e4ebdd", true);
  for (const z of [-8, -4.8, -1.6, 1.6, 4.8]) {
    caja(padre, 31.15, 0.009, 0.025, "#93958a", 0, 0.052, z, false);
  }
}

function entorno(padre) {
  caja(padre, 112, .76, 4.47, "carbon", 0, -.299, 14.85, false);
  caja(padre, 72.2, .12, 1.22, "plata", -19.9, .115, 11.99);
  caja(padre, 34.9, .12, 1.22, "plata", 38.55, .115, 11.99);
  caja(padre, 112, .12, .24, "plata", 0, .105, 17.03);
  caja(padre, 5.12, .75, 4.05, "#55605a", 18.62, -.309, 10.61);
  caja(padre, .085, .012, 1.85, "crema", 20.78, .073, 11.53, false);
  for (const signo of [-1, 1]) {
    for (let dx = 0; dx < 38; dx += 2.7) caja(padre, 1.44, 0.012, 0.08, "crema", signo * (16.8 + dx), 0.089, 14.84, false);
  }
  for (const [x, z, escala] of [[-17.6, -5.9, .86], [-18.5, -9.0, 1], [-13.2, -13.6, 1.12],
    [-7.9, -13.4, .77], [5.4, -14.1, .94], [10.7, -14.5, 1.16], [17.5, -12.1, 1], [19.2, -8.0, .73]]) {
    const arbol = grupo(padre, x, -0.68, z);
    arbol.scale.setScalar(escala);
    cilindro(arbol, .14, 2.32, "madera", 0, 1.16, 0, 6);
    malla(arbol, new T.IcosahedronGeometry(1.14, 1), "#425b46", 0, 2.86, -.13).scale.set(.95, 1.14, .92);
    malla(arbol, new T.IcosahedronGeometry(.82, 0), "#526b51", .35, 3.24, .42).rotation.y = .68;
    malla(arbol, new T.IcosahedronGeometry(.67, 0), "#355443", -.43, 2.75, .38);
  }
  for (const x of [-12.4, 12.5]) {
    for (const dx of [-.76, .76]) caja(padre, .13, .012, 3.2, "#495650", x + dx, .073, 6.9, false);
    for (const dx of [-1.58, 1.58]) {
      cilindro(padre, .095, .51, "dorado", x + dx, .33, 5.47);
      cilindro(padre, .102, .10, "carbon", x + dx, .49, 5.47);
    }
  }
  for (const x of [-5.5, 4.8]) {
    const flecha = grupo(padre, x, .075, 10.57);
    caja(flecha, 1.1, .009, .12, "crema", 0, 0, 0, false);
    caja(flecha, .46, .009, .11, "crema", .48, 0, -.14, false).rotation.y = -.65;
    caja(flecha, .46, .009, .11, "crema", .48, 0, .14, false).rotation.y = .65;
  }
}

function rueda(padre, radio, ancho, x, y, z) {
  const eje = grupo(padre, x, y, z);
  cilindro(eje, radio, ancho, "negro", 0, 0, 0, 10).rotation.z = Math.PI / 2;
  cilindro(eje, radio * 0.53, ancho + 0.026, "plata", 0, 0, 0, 6).rotation.z = Math.PI / 2;
  return eje;
}

function camion(padre, color) {
  const objeto = grupo(padre);
  const auto = grupo(objeto);
  const ruedas = [];
  caja(auto, 1.32, 0.23, 3.42, "negro", 0, 0.50, 0);
  caja(auto, 1.29, 0.84, 1.16, color, 0, 0.93, 1.03);
  caja(auto, 1.24, 0.19, 1.04, color, 0, 1.44, 0.99);
  caja(auto, 1.06, 0.37, 0.04, "vidrio", 0, 1.23, 1.61).rotation.x = -0.14;
  for (const x of [-0.66, 0.66]) {
    caja(auto, 0.035, 0.36, 0.63, "vidrio", x, 1.22, 1.08);
    caja(auto, 0.16, 0.12, 0.17, "negro", x * 1.22, 1.14, 1.53);
    caja(auto, 0.24, 0.126, 0.055, "crema", x * 0.75, 0.75, 1.63);
    caja(auto, 0.16, 0.13, 0.045, "rojo", x * 0.88, 0.62, -1.76);
    for (const z of [-1.04, 0.99]) ruedas.push(rueda(objeto, 0.34, 0.19, x * 0.93, 0.35, z));
  }
  caja(auto, 0.43, 0.22, 0.056, "hierro", 0, 0.72, 1.66);
  caja(auto, 1.52, .10, 2.25, "blanco", 0, 1.82, -.62);
  caja(auto, 1.52, .13, 2.25, "hierro", 0, .69, -.62);
  caja(auto, 1.52, 1.21, .08, "blanco", 0, 1.24, .49);
  caja(auto, 1.56, 0.14, 2.27, color, 0, 0.79, -0.62);
  for (const x of [-0.755, 0.755]) {
    caja(auto, .08, 1.20, 2.25, "blanco", x * .95, 1.24, -.62);
    for (let z = -1.62; z <= 0.42; z += 0.28) caja(auto, 0.022, 1.19, 0.04, "plata", x, 1.25, z);
  }
  const puertas = [-1, 1].map((lado) => {
    const bisagra = grupo(objeto, lado * .71, 1.29, -1.75);
    caja(bisagra, .69, 1.12, .046, "plata", lado * -.35, 0, 0);
    caja(bisagra, .022, .99, .043, "hierro", lado * -.50, 0, -.030);
    caja(bisagra, .14, .045, .04, "carbon", lado * -.59, -.16, -.04);
    return bisagra;
  });
  const luces = grupo(objeto);
  const freno = grupo(objeto);
  for (const x of [-.49, .49]) {
    luz(luces, "#ffde9c", x, .75, 1.66, .23, .10);
    luz(freno, "#ff4f31", x * 1.18, .62, -1.78, .15, .095);
  }
  return { objeto, ruedas, luces, freno, puertas };
}

function utilitario(padre, color) {
  const objeto = grupo(padre);
  const coche = grupo(objeto);
  const ruedas = [];
  caja(coche, 0.97, 0.32, 1.88, color, 0, 0.35, 0);
  caja(coche, 0.89, 0.44, 0.86, color, 0, 0.68, 0.10);
  caja(coche, 0.77, 0.23, 0.035, "vidrio", 0, 0.72, 0.543).rotation.x = -0.22;
  caja(coche, 0.73, 0.35, 0.72, "blanco", 0, 0.64, -0.68);
  for (const x of [-0.47, 0.47]) {
    caja(coche, 0.027, 0.23, 0.58, "vidrio", x, 0.71, 0.13);
    for (const z of [-0.66, 0.62]) ruedas.push(rueda(objeto, 0.22, 0.125, x, 0.24, z));
  }
  const luces = grupo(objeto);
  for (const x of [-.36, .36]) luz(luces, "#ffdfb0", x, .39, .95, .13, .075);
  return { objeto, ruedas, luces };
}

function montacarga(padre, color) {
  const auto = grupo(padre);
  caja(auto, 0.81, 0.44, 1.23, color, 0, 0.42, -0.12);
  caja(auto, 0.81, 0.32, 0.45, color, 0, 0.65, -0.49);
  caja(auto, 0.36, 0.17, 0.32, "negro", 0, 0.68, -0.1);
  caja(auto, 0.34, 0.29, 0.10, "negro", 0, 0.83, -0.23);
  caja(auto, 0.86, 0.10, 0.84, "dorado", 0, 1.28, -0.12);
  const ruedas = [];
  const horquillas = grupo(auto);
  const { alturaApoyo, alcance, escala, holgura } = PALETA_MONTACARGAS;
  const alturaCarga = alturaApoyo - PISO_BODEGA - holgura;
  const alturaHorquilla = alturaCarga + ALTURA_TACOS_PALETA * escala - .03;
  caja(horquillas, .65, .14, .05, "hierro", 0, alturaHorquilla + .05, .52);
  for (const x of [-0.36, 0.36]) {
    for (const z of [-0.47, 0.22]) {
      caja(auto, 0.06, 0.66, 0.06, "negro", x, 0.94, z);
      ruedas.push(rueda(auto, 0.175, 0.13, x, 0.175, z));
    }
    caja(auto, 0.10, 1.21, 0.11, "hierro", x * 0.76, 0.69, 0.44);
    caja(horquillas, 0.105, 0.06, 0.62, "plata", x * 0.46, alturaHorquilla, 0.845);
  }
  caja(auto, 0.64, 0.10, 0.10, "hierro", 0, 0.85, 0.44);
  malla(auto, cascoConductor, "dorado", 0, 1.1, -0.04);
  const carga = pallet(horquillas, 0, alturaCarga, alcance);
  carga.scale.setScalar(escala);
  const baliza = luz(auto, "#ffad4b", -.29, 1.41, -.28, .14, .14);
  return { objeto: auto, ruedas, horquillas, carga, baliza };
}

function luz(padre, color, x, y, z, ancho, alto) {
  const forma = new T.Mesh(geometriaCaja, new T.MeshBasicMaterial({ color, toneMapped: false }));
  forma.position.set(x, y, z);
  forma.scale.set(ancho, alto, .028);
  padre.add(forma);
  return forma;
}

function persona(padre, indice) {
  const actor = grupo(padre);
  const torso = grupo(actor, 0, .50, 0);
  const ropa = indice % 3 ? "naranja" : "lima";
  const cuerpo = malla(torso, chaleco, ropa, 0, 0.26, 0);
  cuerpo.rotation.y = Math.PI / 4;
  caja(torso, 0.32, 0.065, 0.26, "crema", 0, 0.16, 0, false);
  const cabeza = grupo(torso, 0, .59, .01);
  malla(cabeza, cara, ["piel", "#996549", "#d4a480"][indice % 3], 0, .01, 0);
  malla(cabeza, casco, "dorado", 0, .06, .008);
  caja(cabeza, 0.32, 0.047, 0.22, "dorado", 0, .062, .085);
  const piernas = [];
  const rodillas = [];
  const brazos = [];
  const codos = [];
  for (const x of [-0.085, 0.085]) {
    const cadera = grupo(actor, x, 0.5, 0);
    caja(cadera, 0.135, 0.235, 0.13, "carbon", 0, -0.10, 0);
    const rodilla = grupo(cadera, 0, -.22, 0);
    caja(rodilla, .12, .21, .12, "carbon", 0, -.091, 0);
    caja(rodilla, 0.14, 0.09, 0.22, "negro", 0, -0.23, 0.044);
    piernas.push(cadera);
    rodillas.push(rodilla);
    const hombro = grupo(torso, x * 2.46, 0.41, 0);
    caja(hombro, 0.095, 0.20, 0.11, indice % 2 ? "turquesa" : "azul", 0, -0.081, 0);
    const codo = grupo(hombro, 0, -.18, 0);
    caja(codo, 0.089, 0.13, 0.10, indice % 2 ? "turquesa" : "azul", 0, -.055, 0);
    caja(codo, 0.087, 0.095, 0.088, "piel", 0, -0.145, 0.009);
    brazos.push(hombro);
    codos.push(codo);
  }
  return { actor, piernas, rodillas, brazos, codos, torso, cabeza };
}

function compactar(arquitectura, material) {
  arquitectura.updateMatrixWorld(true);
  const origen = arquitectura.matrixWorld.clone().invert();
  const transformar = new T.Matrix4();
  const lotes = new Map();
  const nodos = [];
  arquitectura.traverse((nodo) => {
    if (!nodo.isMesh || nodo.material.map || nodo.material.isMeshBasicMaterial) return;
    const sombra = nodo.castShadow;
    if (!lotes.has(sombra)) lotes.set(sombra, []);
    const geometria = nodo.geometry.index ? nodo.geometry.toNonIndexed() : nodo.geometry.clone();
    geometria.applyMatrix4(transformar.multiplyMatrices(origen, nodo.matrixWorld));
    const colores = new Float32Array(geometria.attributes.position.count * 3);
    for (let i = 0; i < colores.length; i += 3) nodo.material.color.toArray(colores, i);
    geometria.setAttribute("color", new T.BufferAttribute(colores, 3));
    lotes.get(sombra).push(geometria);
    nodos.push(nodo);
  });
  for (const nodo of nodos) {
    nodo.removeFromParent();
    if (!formasCompartidas.has(nodo.geometry)) nodo.geometry.dispose();
  }
  for (const [sombra, geometrias] of lotes) {
    const forma = new T.Mesh(mergeGeometries(geometrias), material);
    forma.castShadow = sombra;
    forma.receiveShadow = true;
    arquitectura.add(forma);
    geometrias.forEach((geometria) => geometria.dispose());
  }
  const grupos = [];
  arquitectura.traverse((nodo) => { if (nodo.isGroup && nodo !== arquitectura) grupos.push(nodo); });
  for (const nodo of grupos.reverse()) if (!nodo.children.length) nodo.removeFromParent();
  arquitectura.traverse((nodo) => { nodo.matrixAutoUpdate = false; });
}

function instanciar(escena, dinamica, materialSolido) {
  const materialEmisivo = new T.MeshBasicMaterial({ toneMapped: false });
  const porGeometria = new Map();
  const porNodo = new Map();
  dinamica.traverse((nodo) => {
    if (!nodo.isMesh) return;
    const clave = nodo.material.isMeshBasicMaterial ? materialEmisivo : nodo.geometry;
    if (!porGeometria.has(clave)) porGeometria.set(clave, { geometria: nodo.geometry, capacidad: 0, usadas: 0 });
    const lote = porGeometria.get(clave);
    lote.capacidad++;
    porNodo.set(nodo, lote);
  });
  for (const [clave, lote] of porGeometria) {
    const material = clave === materialEmisivo ? materialEmisivo : materialSolido;
    const malla = new T.InstancedMesh(lote.geometria, material, lote.capacidad);
    malla.receiveShadow = material === materialSolido;
    malla.frustumCulled = false;
    malla.instanceMatrix.setUsage(T.DynamicDrawUsage);
    malla.setColorAt(0, new T.Color());
    malla.instanceColor.setUsage(T.DynamicDrawUsage);
    malla.count = 0;
    escena.add(malla);
    lote.malla = malla;
  }
  return () => {
    for (const lote of porGeometria.values()) lote.usadas = 0;
    dinamica.traverseVisible((nodo) => {
      nodo.updateWorldMatrix(false, false);
      const lote = porNodo.get(nodo);
      if (!lote) return;
      const indice = lote.usadas++;
      lote.malla.setMatrixAt(indice, nodo.matrixWorld);
      lote.malla.setColorAt(indice, nodo.material.color);
    });
    for (const { malla, usadas } of porGeometria.values()) {
      malla.count = usadas;
      if (!usadas) continue;
      malla.instanceMatrix.addUpdateRange(0, usadas * 16);
      malla.instanceColor.addUpdateRange(0, usadas * 3);
      malla.instanceMatrix.needsUpdate = true;
      malla.instanceColor.needsUpdate = true;
    }
  };
}

const puntoDeCalle = (x, z) => new T.Vector3(x, .063, z);

function rutasCamion(x, z) {
  const fondoReversa = 9.48;
  const entrada = new T.CurvePath();
  const salida = new T.CurvePath();
  const linea = (ruta, ...puntos) => ruta.add(new T.LineCurve3(...puntos.map(([px, pz]) => puntoDeCalle(px, pz))));
  const curva = (ruta, ...puntos) => ruta.add(new T.CubicBezierCurve3(...puntos.map(([px, pz]) => puntoDeCalle(px, pz))));
  linea(entrada, [-54, 13.65], [15.25, 13.65]);
  curva(entrada, [15.25, 13.65], [17.20, 13.65], [18.38, 12.25], [18.38, 10.40]);
  curva(entrada, [18.38, 10.40], [18.38, 8.62], [16.82, 7.62], [15.20, 7.62]);
  linea(entrada, [15.20, 7.62], [x + 2.15, 7.62]);
  curva(entrada, [x + 2.15, 7.62], [x + .88, 7.62], [x, 8.22], [x, 9.16]);
  linea(entrada, [x, 9.16], [x, fondoReversa]);
  linea(salida, [x, z], [x, z + .65]);
  curva(salida, [x, z + .65], [x, 8.76], [x + 1.10, 9.26], [x + 2.10, 9.26]);
  linea(salida, [x + 2.10, 9.26], [16.30, 9.26]);
  curva(salida, [16.30, 9.26], [18.25, 9.26], [18.45, 10.45], [18.60, 11.45]);
  curva(salida, [18.60, 11.45], [18.75, 12.45], [19.73, 13.65], [22.10, 13.65]);
  linea(salida, [22.10, 13.65], [54, 13.65]);
  return {
    entrada,
    reversa: new T.LineCurve3(puntoDeCalle(x, fondoReversa), puntoDeCalle(x, z)),
    salida,
  };
}

export function armarPlanta(escena) {
  const materialArquitectura = new T.MeshLambertMaterial({ flatShading: true, vertexColors: true });
  const materialActores = new T.MeshLambertMaterial({ flatShading: true });
  const estatica = grupo(escena);
  const techoRecepcion = new T.Group();
  fachada(estatica, techoRecepcion);
  entorno(estatica);
  for (const z of [-6.95, -3.88, -0.83]) {
    estanteria(estatica, -14.45, z, 4, Math.abs(Math.round(z)));
    estanteria(estatica, 7.6, z, 4, Math.abs(Math.round(z)) + 1);
  }
  for (const x of [-14.2, -10.5, 8.1, 13.3]) {
    pallet(estatica, x, PISO_BODEGA, 3.21, x < 0 ? 2 : 1);
    pallet(estatica, x + 1.28, PISO_BODEGA, 3.18, 1, "verde");
  }
  mesa(estatica, -3.9, 1.9);
  mesa(estatica, 3.6, -6.65);
  mesa(estatica, 3.42, 2.66, false, PUESTOS.mesaSalida.altura);
  mesaDeTraspaso(estatica, PUESTOS.mesaEntrada);
  mesaDeTraspaso(estatica, PUESTOS.mesaRecepcion);
  for (const { inicio, fin, z } of Object.values(PUESTOS_MONTACARGAS)) {
    const distanciaHorquillas = PALETA_MONTACARGAS.alcance * Math.sign(fin - inicio);
    apoyoDePaleta(estatica, inicio + distanciaHorquillas, z);
    apoyoDePaleta(estatica, fin + distanciaHorquillas, z);
  }
  clasificador(estatica);
  peligro(estatica, -0.9, -4.18, 8.25);
  peligro(estatica, 4.96, -0.75, 5.37, Math.PI / 2);
  for (const x of [-2.8, 1.8]) {
    for (const z of [-3.86, -2.41]) caja(estatica, 0.15, 1.62, 0.15, "turquesa", x, 0.85, z);
    caja(estatica, 0.17, 0.22, 1.6, "turquesa", x, 1.68, -3.12);
    caja(estatica, 0.11, 0.12, 0.34, "lima", x, 1.55, -3.12);
  }
  for (const [x, z] of [[-4.7, -7.9], [5.75, -7.8], [14.4, 1.2], [-15.1, 1.3]]) {
    cilindro(estatica, 0.33, 0.58, "turquesa", x, 0.38, z);
    cilindro(estatica, 0.35, 0.09, "gris", x, 0.68, z);
  }
  compactar(estatica, materialArquitectura);
  estatica.add(techoRecepcion);

  const dinamica = new T.Group();
  const luminarias = grupo(dinamica);
  for (const [x, y, z] of LUMINARIAS) {
    luz(luminarias, "#ffe0a1", x, y, z, .38, .12);
  }
  const muelle = luz(dinamica, "#ffd48e", -10.87, 2.50, 4.17, .22, .24);
  const camiones = [
    { ...camion(dinamica, "dorado"), tipo: "pedido_despachado", rutas: rutasCamion(12.5, 7) },
    { ...camion(dinamica, "azul"), tipo: "recepcion_registrada", rutas: rutasCamion(-12.4, 6.9) },
  ];
  const carril = new T.LineCurve3(puntoDeCalle(54, 15.92), puntoDeCalle(-54, 15.92));
  const trafico = ["dorado", "azul"].map((color) => ({ ...utilitario(dinamica, color), ruta: carril }));
  const montacargas = Object.entries(PUESTOS_MONTACARGAS).map(([zona, puesto], i) => {
    const mercancia = pallet(dinamica, 0, 0, 0);
    mercancia.scale.setScalar(PALETA_MONTACARGAS.escala);
    return { ...montacarga(dinamica, ["dorado", "naranja", "turquesa"][i]), mercancia, zona, puesto };
  });
  const puestos = [
    { x: -11.25, z: -1.62, angulo: 0 },
    { x: 10, z: -1.62, angulo: 0 },
    { x: -.1, z: -2.37, angulo: Math.PI },
    { x: 1.45, z: 3.40, angulo: Math.PI / 2 },
  ];
  const operarios = puestos.map((puesto, i) => ({ ...persona(dinamica, i), puesto }));
  const descarga = { operario: persona(dinamica, 4), paquete: paqueteDeTrabajo(dinamica, "verde") };
  const cintas = { entrada: persona(dinamica, 5), salida: persona(dinamica, 6), paquete: paqueteDeTrabajo(dinamica, "crema") };
  for (const { actor } of [descarga.operario, cintas.entrada, cintas.salida]) actor.scale.y = 1.085;

  const focos = {};
  for (const [id, x, z, ancho, largo] of [["A", -10.7, -2.62, 8.6, 12.2], ["B", 11.07, -2.7, 8.68, 12.4], ["recepcion", -12.4, 6.12, 4.4, 6.4],
    ["planta", -0.2, -0.44, 10.6, 7], ["ruta", 0, 8.35, 28.0, 5], ["calle", 0, 14.85, 30, 3.9]]) {
    const puntos = [[x - ancho / 2, z - largo / 2], [x + ancho / 2, z - largo / 2],
      [x + ancho / 2, z + largo / 2], [x - ancho / 2, z + largo / 2]];
    const vertices = puntos.map(([px, pz]) => new T.Vector3(px, 0.118, pz));
    const contorno = new T.LineLoop(new T.BufferGeometry().setFromPoints(vertices), new T.LineBasicMaterial({ color: PALETA.lima }));
    contorno.visible = false;
    focos[id] = contorno;
    escena.add(contorno);
  }
  const actualizarActores = instanciar(escena, dinamica, materialActores);
  return { actualizarActores, camiones, cintas, descarga, dinamica, estatica, focos, luminarias,
    materialArquitectura, materialActores, montacargas, muelle, operarios, techoRecepcion, trafico };
}

export function liberarPlanta(...raices) {
  const geometrias = new Set();
  const materiales = new Set();
  const materialesDePaleta = new Set(cacheMaterial.values());
  for (const raiz of raices) {
    raiz.traverse((nodo) => {
      if (nodo.isInstancedMesh) nodo.dispose();
      if (nodo.geometry && !formasCompartidas.has(nodo.geometry)) geometrias.add(nodo.geometry);
      if (nodo.material && !materialesDePaleta.has(nodo.material)) materiales.add(nodo.material);
    });
  }
  geometrias.forEach((forma) => forma.dispose());
  materiales.forEach((apariencia) => {
    apariencia.map?.dispose();
    apariencia.dispose();
  });
}
