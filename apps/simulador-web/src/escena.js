import * as T from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { animarOperacion } from "./animacion-planta.js";
import { CAPA_ARQUITECTURA, cacheDeArquitectura } from "./arquitectura-cache.js";
import { prepararIluminacion, sombrasDeActores } from "./iluminacion.js";
import { armarPlanta, liberarPlanta } from "./planta.js";
import { luzDelTurno } from "./movimiento.js";
import { MINUTO } from "./reproduccion.js";

const OBJETIVO = new T.Vector3(0, 0.65, 2.85);
const POSICION = new T.Vector3(35, 34, 42);
const VISTA_RECEPCION = new T.Vector3(34, 36, -24).normalize();
const COLOR_ACTIVIDAD = new T.Color("#9cddb0");
const COLOR_INCIDENCIA = new T.Color("#ffb85f");
const AIRE_DIURNO = new T.Color("#203028");
const AIRE_NOCTURNO = new T.Color("#0c1720");
const SOL_CENITAL = new T.Color("#ffefd5");
const SOL_BAJO = new T.Color("#ffb470");
const ESCALAS_GPU = [1, .84, .70];
const ESCALAS_SOFTWARE = [1, .82, .68, .58];
const FOCO = {
  A: new T.Vector3(-9.75, 0.65, -2.3),
  B: new T.Vector3(10.17, 0.66, -2.4),
  planta: new T.Vector3(0, 0.61, -1.45),
  recepcion: new T.Vector3(-11.7, 0.53, 5.5),
  ruta: new T.Vector3(0, 0.44, 8.7),
  calle: new T.Vector3(0, 0.12, 14.7),
};

export function montarEscena(contenedor, encuadre, controles, leerEstado, alPrimerDibujo) {
  const escena = new T.Scene();
  escena.background = new T.Color("#19241f");
  escena.fog = new T.Fog("#19241f", 68, 129);
  const canvas = document.createElement("canvas");
  const powerPreference = "high-performance";
  const contexto = canvas.getContext("webgl2", { alpha: false, antialias: false, powerPreference });
  if (!contexto) throw new Error("WebGL 2 no está disponible");
  const info = contexto.getExtension("WEBGL_debug_renderer_info");
  const porSoftware = Boolean(info && /swiftshader|llvmpipe|lavapipe|software rasterizer/i.test(contexto.getParameter(info.UNMASKED_RENDERER_WEBGL)));
  // El suavizado por muestras múltiples se reserva para la GPU. En CPU prima la continuidad de la reproducción.
  if (!porSoftware) contexto.getExtension("WEBGL_lose_context")?.loseContext();
  const renderer = porSoftware
    ? new T.WebGLRenderer({ canvas, context: contexto, powerPreference })
    : new T.WebGLRenderer({ antialias: true, powerPreference });
  const escalasRender = porSoftware ? ESCALAS_SOFTWARE : ESCALAS_GPU;
  const limiteMuyLentos = porSoftware ? 2 : 4;
  renderer.shadowMap.enabled = !porSoftware;
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.type = T.BasicShadowMap;
  renderer.toneMapping = T.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.08;
  renderer.domElement.setAttribute("role", "img");
  renderer.domElement.setAttribute("aria-label", "Planta isométrica con bodegas, montacargas, operarios y camiones");
  contenedor.append(renderer.domElement);

  const camara = new T.OrthographicCamera(-24, 24, 17, -17, 0.1, 180);
  camara.position.copy(POSICION);
  const control = new OrbitControls(camara, renderer.domElement);
  // Los gestos verticales desplazan la página hacia la actividad de la corrida.
  renderer.domElement.style.touchAction = "pan-y";
  control.target.copy(OBJETIVO);
  control.enableDamping = true;
  control.dampingFactor = 0.11;
  control.maxPolarAngle = Math.PI / 2.22;
  control.minPolarAngle = Math.PI / 6;
  control.minZoom = 0.7;
  control.maxZoom = 3.2;
  control.zoomSpeed = 0.72;
  control.rotateSpeed = 0.6;
  control.update();
  control.saveState();

  const suelo = new T.Mesh(
    new T.PlaneGeometry(165, 165),
    new T.MeshLambertMaterial({ color: "#29362e" }),
  );
  suelo.rotation.x = -Math.PI / 2;
  suelo.position.y = -0.68;
  suelo.receiveShadow = true;
  escena.add(suelo);
  const cuadricula = new T.GridHelper(90, 45, "#455349", "#3a4a40");
  cuadricula.position.y = -0.669;
  cuadricula.material.transparent = true;
  cuadricula.material.depthWrite = false;
  escena.add(cuadricula);

  const cielo = new T.HemisphereLight("#e4efee", "#657063", 1.95);
  escena.add(cielo);
  const sol = new T.DirectionalLight("#fff0ce", 2.45);
  sol.position.set(-19, 32, 8);
  sol.castShadow = true;
  sol.shadow.mapSize.setScalar(1536);
  Object.assign(sol.shadow.camera, { left: -26, right: 26, top: 23, bottom: -24, near: 1, far: 79 });
  sol.shadow.normalBias = 0.035;
  sol.shadow.bias = -0.0004;
  escena.add(sol);
  const ambiente = new T.DirectionalLight("#b9ddd5", 0.82);
  ambiente.position.set(17, 12, -15);
  escena.add(ambiente);

  const planta = armarPlanta(escena);
  const { camiones, dinamica, estatica, focos, luminarias, materialArquitectura, materialActores, montacargas, operarios, techoRecepcion, trafico } = planta;
  const iluminacion = prepararIluminacion(porSoftware, suelo.material, materialArquitectura, materialActores);
  const sombras = sombrasDeActores(escena, montacargas.length + operarios.length + camiones.length + trafico.length + 3);
  let cache;
  if (porSoftware) {
    for (const luz of [cielo, sol, ambiente]) luz.layers.enable(CAPA_ARQUITECTURA);
    for (const nodo of [estatica, suelo, cuadricula]) nodo.traverse((objeto) => objeto.layers.set(CAPA_ARQUITECTURA));
    cache = cacheDeArquitectura(renderer, escena, camara);
  }
  const marcas = Object.entries(focos).map(([id, contorno]) => {
    const marca = contorno.clone();
    marca.material = contorno.material.clone();
    marca.material.transparent = true;
    marca.material.depthWrite = false;
    marca.position.y += 0.025;
    escena.add(marca);
    return [id, marca];
  });
  let redibujar = true;
  let redimensionar = true;
  let primerDibujo = true;
  let enPantalla = true;
  let solicitud = null;
  let ancho = 0;
  let alto = 0;
  let anchoEncuadre = 0;
  let altoEncuadre = 0;
  let marchaAnterior = false;
  let nivel = porSoftware ? 2 : 0;
  let muestras = 0;
  let lentos = 0;
  let muyLentos = 0;
  let fluidos = 0;
  const medidasRender = new T.Vector2();
  const aplicarResolucion = (enMarcha) => {
    const softwareEnMarcha = enMarcha && porSoftware;
    const presupuesto = softwareEnMarcha ? 1_000_000 : 4_200_000;
    const maximoDpr = softwareEnMarcha ? 1.25 : 1.5;
    const base = Math.min(window.devicePixelRatio, maximoDpr, Math.sqrt(presupuesto / (ancho * alto)));
    const escala = enMarcha ? base * escalasRender[nivel] : base;
    renderer.getSize(medidasRender);
    if (medidasRender.x !== ancho || medidasRender.y !== alto || renderer.getPixelRatio() !== escala) {
      renderer.setDrawingBufferSize(ancho, alto, escala);
      cache?.ajustar();
    }
    redimensionar = false;
  };
  const ajustar = () => {
    const nuevoAncho = contenedor.clientWidth;
    const nuevoAlto = contenedor.clientHeight;
    const nuevoAnchoEncuadre = encuadre.clientWidth;
    if (!nuevoAncho || !nuevoAlto || !nuevoAnchoEncuadre) return;
    const altoVisible = Math.round(controles.getBoundingClientRect().top - contenedor.getBoundingClientRect().top);
    const nuevoAltoEncuadre = Math.max(nuevoAlto / 2, Math.min(nuevoAlto, altoVisible));
    const cambioLienzo = ancho !== nuevoAncho || alto !== nuevoAlto;
    if (!cambioLienzo && anchoEncuadre === nuevoAnchoEncuadre && altoEncuadre === nuevoAltoEncuadre) return;
    ancho = nuevoAncho;
    alto = nuevoAlto;
    anchoEncuadre = nuevoAnchoEncuadre;
    altoEncuadre = nuevoAltoEncuadre;
    const aspecto = ancho / alto;
    const ventana = alto * Math.max(27.5 / altoEncuadre, 46.7 / anchoEncuadre);
    camara.left = -ventana * aspecto / 2;
    camara.right = ventana * aspecto / 2;
    camara.top = ventana / 2;
    camara.bottom = -ventana / 2;
    camara.setViewOffset(ancho, alto, (ancho - anchoEncuadre) / 2, (alto - altoEncuadre) / 2, ancho, alto);
    redibujar = true;
    redimensionar ||= cambioLienzo;
    solicitarDibujo();
  };
  const observador = new ResizeObserver(ajustar);
  observador.observe(contenedor);
  observador.observe(encuadre);
  observador.observe(controles);
  const interseccion = new IntersectionObserver(([entrada]) => {
    enPantalla = entrada.isIntersecting;
    cambiarVisibilidad();
  });
  interseccion.observe(contenedor);

  let destino = null;
  let orientacion = null;
  let zonaAnterior = null;
  let zoomDestino = 1;
  let anterior = 0;
  let estadoAnterior;
  let proyeccion = 0;
  let ultimoAviso = false;
  let ultimaSombra = -1;
  let ultimoTiempo;
  let ultimoCorte;
  let ultimoTrabajo;
  let ultimoMovimiento;
  let luzArquitectura;
  const reducir = window.matchMedia("(prefers-reduced-motion: reduce)");
  const punto = new T.Vector3();
  const vistaActual = new T.Vector3();
  const vistaDeseada = new T.Vector3();
  const vistaAntesDeRecepcion = new T.Vector3();
  function solicitarDibujo() {
    if (solicitud === null && enPantalla && ancho && alto && leerEstado().visible && !document.hidden) {
      solicitud = requestAnimationFrame(dibujar);
    }
  }

  function cambiarVisibilidad() {
    anterior = 0;
    if (!enPantalla || document.hidden) {
      if (solicitud !== null) cancelAnimationFrame(solicitud);
      solicitud = null;
    } else {
      solicitarDibujo();
    }
  }

  function adaptarResolucion(intervalo) {
    if (!intervalo) {
      muestras = lentos = muyLentos = fluidos = 0;
      return;
    }
    muestras++;
    if (intervalo > 25) lentos++;
    muyLentos = intervalo > 40 ? muyLentos + 1 : 0;
    fluidos = intervalo <= 19 ? fluidos + 1 : 0;
    if (muestras >= 24 || muyLentos >= limiteMuyLentos) {
      if ((muyLentos >= limiteMuyLentos || lentos >= 12) && nivel < escalasRender.length - 1) {
        nivel++;
        fluidos = 0;
        redimensionar = true;
      } else if (fluidos >= 120 && nivel > 0) {
        nivel--;
        fluidos = 0;
        redimensionar = true;
      }
      muestras = lentos = muyLentos = 0;
    }
  }

  function dibujar(momento) {
    solicitud = null;
    const intervalo = anterior ? momento - anterior : 0;
    const delta = intervalo ? Math.min(intervalo / 1000, .1) : 1 / 60;
    anterior = momento;
    const estado = leerEstado();
    const { visible, reproduciendo, velocidad, actual, corrida, trabajo, zona, avisos } = estado;
    if (!visible) {
      anterior = 0;
      return;
    }
    const movimiento = !reducir.matches;
    const enMarcha = reproduciendo && movimiento;
    const hayAviso = movimiento && Object.values(avisos).some((aviso) => momento < aviso.hasta);
    if (enMarcha !== marchaAnterior) {
      marchaAnterior = enMarcha;
      redimensionar = true;
      muestras = lentos = muyLentos = fluidos = 0;
    }
    if (enMarcha) adaptarResolucion(intervalo);
    const superficieNueva = redibujar || redimensionar;
    const actualizar = superficieNueva || estado !== estadoAnterior || movimiento !== ultimoMovimiento || enMarcha || hayAviso || ultimoAviso;
    if (actual !== estadoAnterior?.actual || corrida !== estadoAnterior?.corrida || !enMarcha) proyeccion = 0;
    else proyeccion = Math.min(.12, proyeccion + delta);
    ultimoAviso = hayAviso;
    estadoAnterior = estado;
    redibujar = false;
    const acercando = Boolean(destino);
    if (destino) {
      const ajuste = movimiento ? 1 - Math.exp(-delta * 8.8) : 1;
      punto.copy(destino).sub(control.target).multiplyScalar(ajuste);
      control.target.add(punto);
      camara.position.add(punto);
      camara.zoom = T.MathUtils.lerp(camara.zoom, zoomDestino, ajuste);
      camara.updateProjectionMatrix();
      if (orientacion) {
        vistaActual.copy(camara.position).sub(control.target);
        const radio = vistaActual.length();
        vistaDeseada.copy(orientacion).multiplyScalar(radio);
        vistaActual.lerp(vistaDeseada, ajuste).setLength(radio);
        camara.position.copy(control.target).add(vistaActual);
        if (vistaActual.normalize().dot(orientacion) > .99998) orientacion = null;
      }
      if (!orientacion && control.target.distanceToSquared(destino) < 0.003 && Math.abs(camara.zoom - zoomDestino) < 0.012) {
        destino = null;
      }
    }
    const cambioCamara = control.update(delta);
    if (!actualizar && !acercando && !cambioCamara) {
      anterior = 0;
      return;
    }
    if (enMarcha || destino || cambioCamara || hayAviso) solicitarDibujo();
    else anterior = 0;
    const tiempo = corrida ? Math.min(corrida.fin - 1, actual + proyeccion * velocidad * MINUTO) : 636 * MINUTO;
    const mostrarTecho = zona !== "recepcion";
    const cambioTecho = techoRecepcion.visible !== mostrarTecho;
    if (cambioTecho) {
      techoRecepcion.visible = mostrarTecho;
      if (!porSoftware) renderer.shadowMap.needsUpdate = true;
    }
    for (const [id, contorno] of Object.entries(focos)) contorno.visible = zona === id;
    for (const [id, marca] of marcas) {
      const aviso = avisos[id];
      marca.visible = Boolean(aviso && momento < aviso.hasta && movimiento);
      if (marca.visible) {
        marca.material.color.copy(aviso.incidencia ? COLOR_INCIDENCIA : COLOR_ACTIVIDAD);
        marca.material.opacity = Math.min(1, (aviso.hasta - momento) / 420);
      }
    }
    if (tiempo !== ultimoTiempo || actual !== ultimoCorte || trabajo !== ultimoTrabajo || movimiento !== ultimoMovimiento) {
      actualizarPlanta(actual, tiempo, corrida?.inicio ?? 0, trabajo, movimiento);
      ultimoCorte = actual;
      ultimoTiempo = tiempo;
      ultimoTrabajo = trabajo;
      ultimoMovimiento = movimiento;
    }
    if (redimensionar) aplicarResolucion(enMarcha);
    if (cache) cache.dibujar(superficieNueva || acercando || cambioCamara || cambioTecho, luzArquitectura);
    else renderer.render(escena, camara);
    if (primerDibujo) {
      primerDibujo = false;
      alPrimerDibujo();
    }
  }

  function actualizarPlanta(corte, tiempo, inicio, trabajo, movimiento) {
    const minutos = (tiempo - inicio) / MINUTO;
    const luzActual = luzDelTurno(tiempo, inicio);
    const { turno, hora } = luzActual;
    const tramoSolar = Math.floor(hora * 4);
    const horaVisual = porSoftware ? Math.floor(tramoSolar / 2) / 2 : tramoSolar / 4;
    const luzSolar = luzDelTurno(inicio + horaVisual * 60 * MINUTO, inicio);
    const { dia, calidez } = porSoftware ? luzSolar : luzActual;
    luzArquitectura = dia > 0 ? horaVisual : -1;
    const noche = 1 - dia;
    cuadricula.material.opacity = .16 + dia * .41;
    escena.background.copy(AIRE_NOCTURNO).lerp(AIRE_DIURNO, dia);
    escena.fog.color.copy(escena.background);
    cielo.intensity = .91 + dia * 1.19;
    sol.intensity = dia * 2.02;
    sol.color.copy(SOL_CENITAL).lerp(SOL_BAJO, calidez * .8);
    // Solo la arquitectura proyecta el mapa solar. Los actores llevan su propia sombra de contacto.
    if (horaVisual !== ultimaSombra && (dia > .04 || ultimaSombra === -1)) {
      ultimaSombra = horaVisual;
      sol.position.set(-16 + (horaVisual - 6) * 2.35, 16 + luzSolar.dia * (14 - luzSolar.calidez * 7), 11 - luzSolar.calidez * 6);
      if (!porSoftware) renderer.shadowMap.needsUpdate = true;
    }
    ambiente.intensity = .25 + dia * .39;
    luminarias.visible = noche > .18;
    iluminacion.fijarNoche(noche);
    sombras.empezar(dia);
    animarOperacion(planta, trabajo, corte, tiempo, minutos, turno, noche, movimiento, sombras);
  }

  const cancelarFoco = () => { destino = null; orientacion = null; solicitarDibujo(); };
  const dejarPasarLaRueda = (evento) => evento.stopImmediatePropagation();
  renderer.domElement.addEventListener("wheel", dejarPasarLaRueda, { capture: true, passive: true });
  control.addEventListener("start", cancelarFoco);
  control.addEventListener("change", solicitarDibujo);
  document.addEventListener("visibilitychange", cambiarVisibilidad);
  reducir.addEventListener("change", solicitarDibujo);
  ajustar();
  return {
    actualizar: solicitarDibujo,
    foco(zona) {
      if (zona === "recepcion" && zonaAnterior !== zona) {
        vistaAntesDeRecepcion.copy(camara.position).sub(control.target).normalize();
        orientacion = VISTA_RECEPCION;
      } else if (zonaAnterior === "recepcion" && zonaAnterior !== zona) {
        orientacion = vistaAntesDeRecepcion;
      }
      zonaAnterior = zona;
      destino = FOCO[zona] || OBJETIVO;
      zoomDestino = zona ? (zona === "ruta" || zona === "calle" ? 1.31 : 1.84) : 1;
      solicitarDibujo();
    },
    zoom(factor) {
      destino = null;
      orientacion = null;
      redibujar = true;
      camara.zoom = T.MathUtils.clamp(camara.zoom * factor, control.minZoom, control.maxZoom);
      camara.updateProjectionMatrix();
      solicitarDibujo();
    },
    reiniciar() {
      destino = null;
      orientacion = null;
      zonaAnterior = null;
      redibujar = true;
      control.reset();
      solicitarDibujo();
    },
    liberar() {
      observador.disconnect();
      interseccion.disconnect();
      document.removeEventListener("visibilitychange", cambiarVisibilidad);
      reducir.removeEventListener("change", solicitarDibujo);
      renderer.domElement.removeEventListener("wheel", dejarPasarLaRueda, true);
      control.removeEventListener("start", cancelarFoco);
      control.removeEventListener("change", solicitarDibujo);
      control.dispose();
      if (solicitud !== null) cancelAnimationFrame(solicitud);
      cache?.liberar();
      iluminacion.liberar();
      liberarPlanta(escena, dinamica);
      sol.shadow.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    },
  };
}
