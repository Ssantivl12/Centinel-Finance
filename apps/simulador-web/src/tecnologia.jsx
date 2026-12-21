import React from "react";
import { ArrowRight, Database, GitBranch, MousePointerClick, ScanSearch } from "lucide-react";
import { CASOS, rutaArquitectura, rutaCaso, rutaDecision } from "./escenarios.jsx";

const etapas = [
  [Database, "La planta registra", "resumen"],
  [ScanSearch, "Centinel investiga", "analisis"],
  [MousePointerClick, "Tú decides", "accion"],
  [GitBranch, "Comparas resultados", "resultado"],
];

const componentes = [
  ["Operación simulada", "Python", "Genera pedidos, entregas y pagos con una fecha de ocurrencia y otra de disponibilidad.", "Ver planta", "/"],
  ["Detección", "Reglas de negocio", "Compara cada hecho con un límite o un patrón, como la frecuencia de compra de un cliente.", "Ver una pausa de pedidos", rutaCaso("fuga")],
  ["Investigación", "Consultas locales", "El agente sigue reglas para elegir hasta dos consultas. Solo puede leer los datos disponibles en el momento del caso.", "Investigar una factura", rutaCaso("mora")],
  ["Verificación", "Controles en Python", "Comprueba a quién pertenece cada dato y cuándo se conoció. Si faltan pruebas, la causa queda abierta.", "Revisar una pérdida", rutaCaso("bajo-costo")],
  ["Decisión", "Políticas y roles", "Cada alternativa indica quién decide y qué límite debe respetar. Una oferta corregida necesita otra aceptación.", "Revisar una oferta", rutaDecision("descuentos")],
  ["Comparación", "React y Three.js", "Python calcula dos desenlaces a partir de los mismos hechos. La web los muestra en paralelo con un reloj común.", "Comparar en planta", "/?vista=comparar&ejemplo=campana&flujo=stock"],
  ["Evaluación", "Python y SQLite", "Las pruebas miden alertas falsas y casos omitidos. SQLite comprueba los importes a partir de cantidades, precios y descuentos.", "Ver las pruebas", "/?vista=evaluacion"],
];

export function Tecnologia({ navegar, ir, flujo }) {
  const caso = CASOS.find(c => c.id === flujo) ?? CASOS.find(c => c.id === "stock");
  return <section className="tecnologia" aria-label="Solución y arquitectura">
    <header>
      <h1>Cómo funciona Centinel</h1>
      <p className="tec-intro">Centinel reúne los hechos detrás de una alerta en una distribuidora.
        Tú eliges cómo responder y comparas qué pasaría con otra decisión.</p>
    </header>
    <section className="tec-ejemplo" aria-labelledby="tec-titulo">
      <header>
        <h2 id="tec-titulo">De la alerta a la decisión</h2>
        <label>Escenario
          <select name="escenario" value={caso.id} onChange={e => ir(rutaArquitectura(e.target.value), false)}>
            {CASOS.map(c => <option key={c.id} value={c.id}>{c.titulo}</option>)}
          </select>
        </label>
      </header>
      <ol role="list" aria-live="polite" aria-atomic="true">
        {etapas.map(([Icono, titulo, campo]) => <li key={campo}>
          <span className="tec-icono"><Icono size={22} aria-hidden="true" /></span>
          <h3>{titulo}</h3>
          <p>{caso[campo]}</p>
        </li>)}
      </ol>
      <footer>
        <a className="boton primario" href={rutaCaso(caso.id)} onClick={navegar}>Explorar este escenario <ArrowRight size={16} aria-hidden="true" /></a>
        <a className="tec-enlace" href={rutaDecision("guia")} onClick={navegar}>Probar el caso guiado</a>
      </footer>
    </section>
    <section className="tec-arquitectura" aria-labelledby="tec-arquitectura">
      <h2 id="tec-arquitectura">Arquitectura de la demo</h2>
      <p>La simulación usa datos sintéticos y reglas locales. Funciona sin modelos de lenguaje ni servicios externos.</p>
      <dl className="tec-capas">
        <div><dt>Simulador · Python</dt><dd>Genera pedidos, pagos y entregas. Cada dato tiene una hora de disponibilidad.</dd></div>
        <div><dt>Agente local · Python</dt><dd>Elige qué consultar según la alerta. Solo lee lo que ya se sabía en ese momento.</dd></div>
        <div><dt>Interfaz · React y Three.js</dt><dd>Muestra la planta y compara tu decisión con otra opción. La operación original se conserva.</dd></div>
      </dl>
      <details>
        <summary>Ver los componentes y probar ejemplos</summary>
        {componentes.map(([titulo, herramienta, motivo, accion, href]) =>
          <article key={titulo}>
            <div><h3>{titulo}</h3><span>{herramienta}</span></div>
            <p>{motivo}</p>
            <a className="tec-enlace" href={href} onClick={navegar}>{accion} →</a>
          </article>)}
      </details>
    </section>
  </section>;
}
