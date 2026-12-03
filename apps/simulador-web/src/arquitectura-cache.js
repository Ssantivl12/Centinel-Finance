import * as T from "three";

export const CAPA_ARQUITECTURA = 1;

// En renderizado por CPU se conserva color y profundidad. Un actor puede quedar delante
// o detrás de la arquitectura usando la misma prueba de profundidad que en un dibujo completo.
export function cacheDeArquitectura(renderer, escena, camara) {
  const plano = new T.PlaneGeometry(2, 2);
  const destino = new T.WebGLRenderTarget(1, 1, {
    type: renderer.extensions.has("EXT_color_buffer_float") ? T.HalfFloatType : T.UnsignedByteType,
    depthTexture: new T.DepthTexture(1, 1),
    minFilter: T.NearestFilter,
    magFilter: T.NearestFilter,
  });
  const material = new T.ShaderMaterial({
    uniforms: { colorPlanta: { value: destino.texture }, profundidadPlanta: { value: destino.depthTexture } },
    vertexShader: `
      varying vec2 punto;
      void main() {
        punto = uv;
        gl_Position = vec4(position.xy, 0.0, 1.0);
      }
    `,
    fragmentShader: `
      uniform sampler2D colorPlanta;
      uniform sampler2D profundidadPlanta;
      varying vec2 punto;
      void main() {
        gl_FragColor = texture2D(colorPlanta, punto);
        gl_FragDepth = texture2D(profundidadPlanta, punto).r;
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }
    `,
  });
  const imagen = new T.Mesh(plano, material);
  imagen.frustumCulled = false;
  const superficie = new T.Scene();
  superficie.add(imagen);
  const camaraPantalla = new T.Camera();
  const medidas = new T.Vector2();
  let ultimaLuz;
  renderer.autoClear = false;

  return {
    ajustar() {
      renderer.getDrawingBufferSize(medidas);
      destino.setSize(medidas.x, medidas.y);
      ultimaLuz = undefined;
    },
    dibujar(cambioCamara, luz) {
      const cielo = escena.background;
      if (cambioCamara || luz !== ultimaLuz) {
        ultimaLuz = luz;
        renderer.setRenderTarget(destino);
        camara.layers.set(CAPA_ARQUITECTURA);
        renderer.clear();
        renderer.render(escena, camara);
      }
      renderer.setRenderTarget(null);
      renderer.clear();
      renderer.render(superficie, camaraPantalla);
      escena.background = null;
      camara.layers.set(0);
      renderer.render(escena, camara);
      escena.background = cielo;
    },
    liberar() {
      plano.dispose();
      material.dispose();
      destino.dispose();
    },
  };
}
