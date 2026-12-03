import * as T from "three";

export const LUMINARIAS = [
  [-10, 3.47, -6.9], [0, 3.47, -6.9], [10, 3.47, -6.9],
  [-12.4, 2.99, 4.8], [12.5, 2.99, 4.8],
  [-14.75, 2.42, 12.48], [0, 2.42, 12.48], [14.75, 2.42, 12.48],
];

const MAPA_ANCHO = 48;
const MAPA_LARGO = 36;
const MAPA_Z = -16;
const APOYOS = [
  [-11.2, -6.95, 3.28, .66], [-11.2, -3.88, 3.28, .66], [-11.2, -.83, 3.28, .66],
  [10.84, -6.95, 3.28, .66], [10.84, -3.88, 3.28, .66], [10.84, -.83, 3.28, .66],
  [-12.4, 4.62, 1.57, 1.0], [12.5, 4.62, 1.57, 1.0], [0, -10.58, 15.9, .15],
];

function mapaNocturno() {
  const resolucion = 128;
  const datos = new Uint8Array(resolucion * resolucion * 4);
  for (let fila = 0; fila < resolucion; fila++) {
    const z = MAPA_Z + (fila + .5) / resolucion * MAPA_LARGO;
    for (let columna = 0; columna < resolucion; columna++) {
      const x = ((columna + .5) / resolucion - .5) * MAPA_ANCHO;
      let suelo = 0;
      let alturaMedia = 0;
      for (const [lx, ly, lz] of LUMINARIAS) {
        const distancia = (x - lx) ** 2 + (z - lz - .1) ** 2;
        const alta = ly - 1.1;
        suelo += (ly ** 2 / (distancia + ly ** 2)) ** 1.8 * 3.1 / ly ** 2;
        alturaMedia += (alta ** 2 / (distancia + alta ** 2)) ** 1.65 * 2.45 / alta ** 2;
      }
      const indice = (fila * resolucion + columna) * 4;
      datos[indice] = Math.min(1, suelo) * 255;
      datos[indice + 1] = Math.min(1, alturaMedia) * 255;
      let sombra = 0;
      for (const [cx, cz, ancho, largo] of APOYOS) {
        const bordeX = Math.max(0, Math.abs(x - cx) - ancho);
        const bordeZ = Math.max(0, Math.abs(z - cz) - largo);
        sombra = Math.max(sombra, 1 - (bordeX ** 2 + bordeZ ** 2) * 2.4);
      }
      datos[indice + 2] = sombra * 255;
      datos[indice + 3] = 255;
    }
  }
  const mapa = new T.DataTexture(datos, resolucion, resolucion);
  mapa.magFilter = T.LinearFilter;
  mapa.minFilter = T.LinearFilter;
  mapa.needsUpdate = true;
  return mapa;
}

export function prepararIluminacion(contactoSuelo, ...materiales) {
  const mapa = mapaNocturno();
  const intensidad = { value: 0 };
  for (const material of materiales) {
    material.onBeforeCompile = (shader) => {
      shader.uniforms.mapaNocturno = { value: mapa };
      shader.uniforms.intensidadNocturna = intensidad;
      shader.uniforms.contactoSuelo = { value: contactoSuelo ? 1 : 0 };
      shader.vertexShader = shader.vertexShader
        .replace("#include <common>", "#include <common>\nvarying vec3 posicionPlanta;")
        .replace("#include <worldpos_vertex>", `#include <worldpos_vertex>
          vec4 posicion = vec4(transformed, 1.0);
          #ifdef USE_INSTANCING
            posicion = instanceMatrix * posicion;
          #endif
          posicionPlanta = (modelMatrix * posicion).xyz;`);
      shader.fragmentShader = shader.fragmentShader
        .replace("#include <common>", `#include <common>
          varying vec3 posicionPlanta;
          uniform sampler2D mapaNocturno;
          uniform float intensidadNocturna;
          uniform float contactoSuelo;`)
        .replace("#include <lights_fragment_end>", `#include <lights_fragment_end>
          if (intensidadNocturna > 0.01 || contactoSuelo > 0.0) {
            vec2 uvPlanta = vec2(posicionPlanta.x / ${MAPA_ANCHO}.0 + 0.5, (posicionPlanta.z - (${MAPA_Z}.0)) / ${MAPA_LARGO}.0);
            vec3 niveles = texture2D(mapaNocturno, uvPlanta).rgb;
            float oclusion = 1.0 - niveles.b * contactoSuelo * 0.34 * (1.0 - smoothstep(0.10, 0.32, posicionPlanta.y));
            reflectedLight.directDiffuse *= oclusion;
            reflectedLight.indirectDiffuse *= oclusion;
            float luzLocal = mix(niveles.r, niveles.g, clamp(posicionPlanta.y / 1.25, 0.0, 1.0));
            reflectedLight.indirectDiffuse += diffuseColor.rgb * vec3(1.0, 0.67, 0.35) * luzLocal * intensidadNocturna;
          }`);
    };
  }
  return { fijarNoche: (noche) => { intensidad.value = noche; }, liberar: () => mapa.dispose() };
}

export function sombrasDeActores(escena, capacidad) {
  const size = 32;
  const datos = new Uint8Array(size * size * 4);
  for (let z = 0; z < size; z++) {
    for (let x = 0; x < size; x++) {
      const distancia = Math.hypot((x + .5) * 2 / size - 1, (z + .5) * 2 / size - 1);
      const i = (z * size + x) * 4;
      datos[i] = datos[i + 1] = datos[i + 2] = 255;
      datos[i + 3] = 255 * Math.max(0, 1 - distancia ** 1.75) ** 1.2;
    }
  }
  const mapa = new T.DataTexture(datos, size, size);
  mapa.magFilter = T.LinearFilter;
  mapa.minFilter = T.LinearFilter;
  mapa.needsUpdate = true;
  const malla = new T.InstancedMesh(
    new T.PlaneGeometry(1, 1).rotateX(-Math.PI / 2),
    new T.MeshBasicMaterial({ color: "#131c17", map: mapa, transparent: true, depthWrite: false, toneMapped: false }),
    capacidad,
  );
  malla.frustumCulled = false;
  malla.instanceMatrix.setUsage(T.DynamicDrawUsage);
  escena.add(malla);
  const matriz = new T.Object3D();
  let usadas = 0;
  return {
    empezar(dia) {
      usadas = 0;
      malla.material.opacity = .39 + dia * .15;
    },
    situar(objeto, ancho, largo, suelo = .12) {
      matriz.position.set(objeto.position.x, suelo + .006, objeto.position.z);
      matriz.rotation.y = objeto.rotation.y;
      matriz.scale.set(ancho, 1, largo);
      matriz.updateMatrix();
      malla.setMatrixAt(usadas++, matriz.matrix);
    },
    aplicar() {
      malla.count = usadas;
      malla.instanceMatrix.needsUpdate = true;
    },
  };
}
