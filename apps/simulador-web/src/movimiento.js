import { DIA, MINUTO } from "./reproduccion.js";

const limitar = (valor) => Math.max(0, Math.min(1, valor));
const modulo = (valor, ciclo) => ((valor % ciclo) + ciclo) % ciclo;
export function suavizar(inicio, fin, valor) {
  const t = limitar((valor - inicio) / (fin - inicio));
  return t * t * (3 - 2 * t);
}

export function luzDelTurno(tiempo, inicio) {
  const hora = modulo(tiempo - inicio, DIA) / (60 * MINUTO);
  const dia = suavizar(5.2, 7.1, hora) * (1 - suavizar(17.05, 18.9, hora));
  const calidez = (1 - suavizar(1.4, 4.0, Math.min(Math.abs(hora - 6), Math.abs(hora - 18)))) * dia;
  return { dia, calidez, turno: suavizar(6.8, 7.3, hora) * (1 - suavizar(19.3, 20.05, hora)), hora };
}

const RECEPCION = "recepcion_registrada";
const DESPACHO = "pedido_despachado";
const DURACION_CAMION = { [RECEPCION]: 36, [DESPACHO]: 24 };
const ESTADIA_CAMION = { [RECEPCION]: .48 * DURACION_CAMION[RECEPCION], [DESPACHO]: .08 * DURACION_CAMION[DESPACHO] };
const ENTRADA_CAMION = 8;
const REVERSA_CAMION = 2;
const DURACION_PALETA = 14;
const DURACION_CINTA = 15;
const DESCARGA_INICIO = .04;
const DESCARGA_FIN = .34;

export const CAJA_TRASPASO = { ancho: .38, alto: .24, fondo: .32 };
export const CINTA = { altura: 1.052, ancho: 1.15, inicioX: -5.02, giroX: 3.34, giroZ: -2.48, ejeSalidaX: 3.96, desvioZ: 1.05 };

export const PUESTOS = {
  descarga: { x: -12.4, z: 5.28, altura: .923, angulo: 0 },
  mesaRecepcion: { x: -11.24, z: 4.31, altura: .92, angulo: 0 },
  mesaEntrada: { x: -4.92, z: -2.18, altura: .98, angulo: Math.PI / 2 },
  entradaCinta: { x: -4.92, z: -3.1, altura: CINTA.altura, angulo: Math.PI / 2 },
  salidaCinta: { x: 4.43, z: 1.88, altura: CINTA.altura, angulo: -Math.PI / 2 },
  mesaSalida: { x: 4.43, z: 2.80, altura: 1.035, angulo: -Math.PI / 2 },
};

export const PISO_BODEGA = .045;
export const PALETA_MONTACARGAS = { alturaApoyo: .23, alcance: .91, escala: .68, holgura: .035 };

export const PUESTOS_MONTACARGAS = {
  A: { inicio: -14.0, fin: -8.45, z: 1.42 },
  B: { inicio: 13.2, fin: 8.45, z: 1.42 },
  planta: { inicio: 3.22, fin: 5.88, z: 3.99 },
};

function programar(lista, hecho, disponible, minutos) {
  const inicio = Math.max(disponible, lista.length ? lista.at(-1).fin + MINUTO : disponible);
  const trabajo = { hecho, inicio, fin: inicio + minutos * MINUTO };
  lista.push(trabajo);
  return trabajo;
}

function programarCamion(lista, hecho, patioLibre, preparado) {
  const { tipo, tiempo } = hecho;
  const inicio = Math.max(tiempo, patioLibre);
  const reversa = inicio + ENTRADA_CAMION * MINUTO;
  const muelle = reversa + REVERSA_CAMION * MINUTO;
  const salida = Math.max(muelle + ESTADIA_CAMION[tipo] * MINUTO, preparado);
  const fin = salida + (DURACION_CAMION[tipo] - ESTADIA_CAMION[tipo] - ENTRADA_CAMION - REVERSA_CAMION) * MINUTO;
  const trabajo = { hecho, inicio, reversa, muelle, salida, fin };
  lista.push(trabajo);
  return trabajo;
}

export function planificarTrabajo(eventos) {
  const camiones = { [RECEPCION]: [], [DESPACHO]: [] };
  const cinta = [];
  const montacargas = { A: [], B: [], planta: [] };
  const preparaciones = new Map();
  let patioLibre = -Infinity;
  for (const hecho of eventos) {
    const { tipo, tiempo, zona } = hecho;
    const bodega = zona === "A" || zona === "B" ? montacargas[zona] : null;
    if (tipo === RECEPCION || tipo === DESPACHO) {
      const preparado = preparaciones.get(hecho.entidad_id) ?? tiempo;
      const camion = programarCamion(camiones[tipo], hecho, patioLibre, preparado);
      patioLibre = camion.fin + 2 * MINUTO;
      if (tipo === RECEPCION) {
        const finDescarga = camion.muelle + DESCARGA_FIN * DURACION_CAMION[tipo] * MINUTO;
        const clasificacion = programar(cinta, hecho, finDescarga, DURACION_CINTA);
        if (bodega) programar(bodega, hecho, clasificacion.fin, DURACION_PALETA);
      }
    } else if (tipo === "pedido_confirmado" && bodega) {
      const surtido = programar(bodega, hecho, tiempo, DURACION_PALETA);
      const clasificacion = programar(cinta, hecho, surtido.fin, DURACION_CINTA);
      const preparado = programar(montacargas.planta, hecho, clasificacion.fin, DURACION_PALETA);
      preparaciones.set(hecho.entidad_id, preparado.fin);
    }
  }
  return { camiones, cinta, montacargas };
}

export function trabajoEnCurso(lista, corte) {
  let bajo = 0;
  let alto = lista.length;
  while (bajo < alto) {
    const medio = (bajo + alto) >>> 1;
    if (lista[medio].inicio <= corte) bajo = medio + 1;
    else alto = medio;
  }
  const trabajo = lista[bajo - 1];
  return trabajo && corte < trabajo.fin ? trabajo : null;
}

export function faseDelTrabajo(trabajo, tiempo) {
  return limitar((tiempo - trabajo.inicio) / (trabajo.fin - trabajo.inicio));
}

export function poseCamion(trabajo, tiempo) {
  const { inicio, reversa, muelle, salida, fin, hecho } = trabajo;
  const recepcion = hecho.tipo === RECEPCION;
  const faseRecepcion = (tiempo - muelle) / (DURACION_CAMION[RECEPCION] * MINUTO);
  let tramo = "salida";
  let avance = suavizar(salida, fin, tiempo);
  if (tiempo < reversa) {
    tramo = "entrada";
    avance = suavizar(inicio, reversa, tiempo);
  } else if (tiempo < muelle) {
    tramo = "reversa";
    avance = suavizar(reversa, muelle, tiempo);
  }
  return {
    tramo,
    avance,
    quieto: tiempo >= muelle && tiempo <= salida,
    apertura: recepcion ? suavizar(0, DESCARGA_INICIO, faseRecepcion) * (1 - suavizar(.37, .48, faseRecepcion)) : 0,
    descarga: recepcion && faseRecepcion >= DESCARGA_INICIO
      ? limitar((faseRecepcion - DESCARGA_INICIO) / (DESCARGA_FIN - DESCARGA_INICIO)) : null,
    parcial: recepcion && hecho.datos.pendientes > 0,
  };
}

export function poseMontacargas(fase) {
  const ida = suavizar(.20, .62, fase);
  const vuelta = suavizar(.78, 1, fase);
  const elevar = suavizar(.13, .20, fase) * (1 - suavizar(.62, .71, fase));
  const ajustarHorquillas = suavizar(.08, .13, fase) * (1 - suavizar(.73, .78, fase));
  return {
    posicion: ida - vuelta,
    altura: elevar * .36 + ajustarHorquillas * PALETA_MONTACARGAS.holgura,
    carga: fase < .13 ? "origen" : fase < .73 ? "horquillas" : "destino",
  };
}

export function poseTraspaso(fase) {
  const acercamiento = suavizar(0, .23, fase);
  const avance = suavizar(.45, .73, fase);
  return {
    avance,
    elevacion: suavizar(.39, .45, fase) * (1 - suavizar(.73, .79, fase)),
    operario: 1 - acercamiento + avance,
    recorrido: acercamiento + avance,
    contacto: suavizar(.23, .39, fase) * (1 - suavizar(.79, .98, fase)),
    paso: suavizar(0, .07, fase) * (1 - suavizar(.16, .23, fase))
      + suavizar(.45, .51, fase) * (1 - suavizar(.67, .73, fase)),
  };
}

export function pasoPorCinta(fase) {
  if (fase < .27) return { tramo: "entrada", avance: fase / .27 };
  if (fase < .75) return { tramo: "cinta", avance: (fase - .27) / .48 };
  return { tramo: "salida", avance: (fase - .75) / .25 };
}
