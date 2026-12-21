import React, { useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, ArrowUpRight, Check, Download, GitBranch, ListChecks, RotateCcw } from "lucide-react";
import { TITULOS, rutaAgentes, rutaDecision as ruta } from "./escenarios.jsx";
import { consultarAgente, FILTROS, guardarTraza, Investigacion, MensajeError } from "./agentes.jsx";
import { dia, hora, pesos } from "./reproduccion.js";
import "./decisiones.css";
import { Medicion } from "./medicion.jsx";
import { Tecnologia } from "./tecnologia.jsx";

const FLUJOS = { guia: "Ferretería Norte", ...TITULOS };
const RUTAS = "/?vista=evaluacion&seccion=rutas";
const EVALUACION = "/?vista=evaluacion";
const CRITERIOS = {
  guia: "El guion fija cuándo responde cada área. Así puedes cambiar una decisión y aislar su efecto sin cambiar el resto de las condiciones.",
  fuga: "Una pausa admite varias causas. Centinel puede consultar Cartera y Bodega para buscar indicios del mismo cliente. Una coincidencia no prueba el motivo.",
  mora: "La verificación del pago tiene una hora y un importe. Una regla calcula el saldo para evitar contar como cobrado un aviso pendiente.",
  stock: "Las unidades recibidas y pendientes deben sumar el saldo inicial. El cálculo conserva esa cantidad aunque cambie el plazo.",
  descuentos: "Los topes dependen del segmento. Compararlos por código permite mostrar qué versión requiere autorización y quién la concede.",
  margen: "El margen se calcula con el neto y el costo. La reacción de la demanda es un supuesto que puedes cambiar, independiente de los modelos de precios.",
  "bajo-costo": "Basta comparar el importe neto con cantidad por costo unitario. La pérdida ya ocurrió y una revisión no puede revertirla.",
};
const medida = ({ valor, unidad }) => unidad === "COP" ? pesos(valor) : valor + " " + unidad;
const claveRuta = (pasos) => pasos.join(",");


export function useConsulta(recurso, params) {
  const clave = params ? new URLSearchParams(params).toString() : null;
  const [intento, repetir] = useState(0);
  const [respuesta, fijar] = useState(null);
  const id = JSON.stringify([recurso, clave, intento]);
  useEffect(() => {
    if (clave === null) return;
    const control = new AbortController();
    consultarAgente(recurso, new URLSearchParams(clave), control.signal)
      .then(datos => { if (!control.signal.aborted) fijar({ id, datos }); })
      .catch(error => { if (!control.signal.aborted) fijar({ id, error }); });
    return () => control.abort();
  }, [recurso, clave, id]);
  return { ...(respuesta?.id === id ? respuesta : {}), reintentar: () => repetir(i => i + 1) };
}

export function Decidir({ datos, elegir, enPlanta = false }) {
  const { etapa, historial } = datos;
  return <>
    {historial.length > 0 && <p className="lab-elecciones">{historial.map(h => h.elegida.titulo).join(" → ")}</p>}
    <div className="lab-momento"><span>{etapa.momento}</span><span>{etapa.rol}</span></div>
    <h2 className="lab-pregunta">{etapa.pregunta}</h2>
    <p className="lab-evidencia">{etapa.evidencia}</p>
    {(datos.investigacion || historial.length > 0) && <p className="lab-meta">Meta simulada · {datos.meta}</p>}
    {!enPlanta && (datos.investigacion || historial.length > 0) &&
      <p className="lab-supuesto"><strong>Supuestos de la proyección</strong> {datos.supuesto}</p>}
    <div className="lab-regla"><ListChecks size={20} aria-hidden="true" /><p>{etapa.regla}</p></div>
    <h3 className="lab-kicker">Elige una acción para simular</h3>
    <div className="lab-opciones">
      {etapa.opciones.map((o, i) => <button key={o.id} type="button" onClick={() => elegir([...historial.map(h => h.elegida.id), o.id])}>
        <span className="lab-letra">{String.fromCharCode(65 + i)}</span>
        <strong>{o.titulo}</strong><span>{o.motivo}</span>
        <ArrowRight aria-hidden="true" size={19} />
      </button>)}
    </div>
  </>;
}

function Linea({ hitos }) {
  return <ol className="lab-hitos">{hitos.map(([momento, texto], i) =>
    <li key={i}><strong>{momento}</strong><span>{texto}</span></li>)}</ol>;
}

function Resultado({ datos, elegir, navegar, comparar }) {
  const { resultado, alternativas, ruta: pasos } = datos;
  const propia = claveRuta(pasos);
  const otras = alternativas.filter(a => claveRuta(a.ruta) !== propia);
  const [seleccion, seleccionar] = useState("");
  const referencia = otras.find(a => claveRuta(a.ruta) === seleccion) || otras[0];
  return <>
    <p className="lab-elecciones">{datos.historial.map(h => h.elegida.titulo).join(" → ")}</p>
    <div className="lab-momento"><span>Resultado simulado</span><span>Sin efectos reales</span></div>
    <h2 className="lab-pregunta">{resultado.titulo}</h2>
    <div className="lab-balance" data-cumple={resultado.cumplida}>
      <strong>{resultado.cumplida ? "Meta cumplida" : "Meta pendiente"} · {datos.meta}</strong>
      <p>{resultado.explicacion}</p>
    </div>
    <p className="lab-supuesto"><strong>Supuestos de la proyección</strong> {datos.supuesto}</p>
    <Linea hitos={resultado.hitos} />
    <div className="lab-contraste">
      {otras.length === 1 ? <h3>Alternativa · {referencia.nombre}</h3> : <label>Comparar tu ruta con
        <select value={claveRuta(referencia.ruta)} onChange={e => seleccionar(e.target.value)}>
          {otras.map(a => <option key={a.nombre} value={claveRuta(a.ruta)}>{a.nombre}</option>)}
        </select>
      </label>}
      <p className="lab-alternativa">{referencia.titulo} · {referencia.explicacion}</p>
      <div className="lab-leyenda"><span>Tu ruta</span><span>Alternativa</span></div>
      {resultado.indicadores.map((m, i) => {
        const otro = referencia.indicadores[i];
        const max = Math.max(1, Math.abs(m.valor), Math.abs(otro.valor));
        const delta = m.valor - otro.valor;
        return <div key={m.nombre} className="lab-comparacion">
          <h3>{m.nombre}<small>{delta === 0 ? "Sin cambio" : (delta > 0 ? "+" : "") + medida({ ...m, valor: delta })}</small></h3>
          {[m, otro].map((valor, indice) => <div className="lab-barra" key={indice}>
            <div aria-hidden="true"><i className={valor.valor < 0 ? "negativo" : ""}
              style={{ width: Math.abs(valor.valor) / max * 100 + "%" }} /></div>
            <span><span className="solo-lectores">{indice ? "Alternativa " : "Tu ruta "}</span>{medida(valor)}</span>
          </div>)}
        </div>;
      })}
      <details><summary>Qué habría pasado · {referencia.titulo}</summary>
        <p>{referencia.nombre}</p><Linea hitos={referencia.hitos} />
      </details>
    </div>
    {comparar && <p className="lab-nota">Esta proyección usa plazos fijos. En planta siguen llegando pedidos, pagos y entregas. El resultado puede cambiar.</p>}
    <div className="lab-acciones">
      {comparar && <a href={comparar} className="boton primario" onClick={navegar}>Comparar en planta <ArrowRight size={17} aria-hidden="true" /></a>}
      <button className={comparar ? "boton secundario" : "boton primario"} onClick={() => elegir([])}><RotateCcw size={16} /> Probar otra ruta</button>
      <a href={RUTAS} className="boton secundario" onClick={navegar}>Ver mis decisiones <ArrowUpRight size={17} /></a>
    </div>
  </>;
}

function Expediente({ datos, elegir, caso, contexto, enlace }) {
  const inv = datos.investigacion;
  return <aside className="lab-expediente">
    <h2><GitBranch size={18} aria-hidden="true" /> Recorrido</h2>
    <ol>
      <li><strong>{caso ? caso.titulo : "Ferretería Norte"}</strong>
        <p>{caso ? caso.entidad + " · " + dia(caso.corte) + ", " + hora(caso.corte) : "Guion independiente · Agosto de 2026"}</p></li>
      {datos.historial.map(({ rol, elegida, momento }, i) =>
      <li key={i}><strong>{elegida.titulo}</strong><p>{rol} · {momento}</p>
          <button onClick={() => elegir(datos.historial.slice(0, i).map(h => h.elegida.id))}>Cambiar decisión</button></li>)}
      <li aria-current="step"><strong>{datos.etapa?.rol || datos.resultado.titulo}</strong>
        <p>{datos.etapa ? "Esperando tu decisión" : "Proyección completada"}</p></li>
    </ol>
    <details><summary>Cómo se analizó el caso</summary>
      {!inv && <p>El guion revela los datos por etapas. Tú asumes el rol indicado.</p>}
      <p>{CRITERIOS[caso?.flujo || "guia"]}</p>
      <p>Las reglas fijan importes, plazos y permisos sin recurrir a un modelo de lenguaje.</p>
    </details>
    <button className="boton secundario" onClick={() => guardarTraza({ ...datos, id: inv?.id || "ferreteria", enlace, contexto })}>
      <Download size={16} /> Descargar registro
    </button>
  </aside>;
}

export function Condiciones({ contexto, cambiar }) {
  return <div className="condiciones" role="group" aria-label="Condiciones">
    <span>Condiciones</span>
    {["base", "tension"].map(valor => <label key={valor}>
      <input type="radio" name="contexto" value={valor} checked={contexto === valor} onChange={() => cambiar(valor)} />
      {valor === "base" ? "Base" : "Adversas"}
    </label>)}
  </div>;
}

export function Decisiones({ flujo, vista, busqueda, corrida, opciones, navegar, ir, registrar, abrirDetalle,
  verMomento, configurar, recargar, fallo }) {
  const query = new URLSearchParams(busqueda);
  const guia = flujo === "guia";
  const revision = corrida?.revisionAgentes;
  const contexto = query.get("contexto") || "base";
  const pasos = query.get("pasos") || "";
  const filtro = Object.hasOwn(FILTROS, query.get("filtro")) ? query.get("filtro") : "todos";
  const decidir = vista === "decisiones";
  const revisar = vista === "agentes" && query.get("revisar") === "1";
  const params = { ...opciones, revision };
  const catalogo = useConsulta("casos", !guia && revision ? params : null);
  const grupo = catalogo.datos?.flujos.find(f => f.id === flujo);
  const casos = grupo?.casos;
  const elegido = query.has("id") ? casos?.find(c => c.id === query.get("id")) :
    decidir ? casos?.find(c => c.proyectable) : casos?.[0];
  const cambio = query.has("revision") && query.get("revision") !== revision;
  const caso = !cambio && (!decidir || elegido?.proyectable) ? elegido : null;
  const origen = guia ? {} : { id: caso?.id, revision };
  const enlace = ruta(flujo, { ...origen, contexto, pasos });
  const actualizar = (contexto, pasos) => ir(ruta(flujo, { ...origen, contexto, pasos,
    ...(!guia && filtro !== "todos" ? { filtro } : {}) }), guia);
  const elegir = lista => actualizar(contexto, claveRuta(lista));
  const consulta = useConsulta(guia ? "guia" : decidir ? "decision" : "investigacion",
    guia ? { contexto, pasos } : caso && decidir ? { ...params, caso: caso.id, contexto, pasos } :
      caso && revisar ? { ...params, caso: caso.id } : null);
  const datos = consulta.datos;
  const eventos = useMemo(() => new Map(corrida?.eventos.map(e => [e.id_evento, e])), [corrida]);
  const principal = useRef(null);
  const investigacion = useRef(null);
  const esperandoCatalogo = !guia && !grupo && !fallo && !catalogo.error && (!corrida || revision);
  const esperandoAnalisis = (guia || ((decidir || revisar) && caso)) && !datos && !consulta.error;
  const enfocarDecision = Boolean(guia || pasos || consulta.error);
  useEffect(() => {
    if (esperandoCatalogo || esperandoAnalisis || (guia && !pasos) || vista === "escenarios") return;
    const respuesta = investigacion.current?.querySelector(".agente-resultado");
    const destino = (enfocarDecision && principal.current) || respuesta || investigacion.current;
    destino?.focus({ preventScroll: true });
    destino?.scrollIntoView({ block: "start" });
  }, [esperandoCatalogo, esperandoAnalisis, enfocarDecision, guia, pasos, vista, caso, datos]);
  useEffect(() => {
    if (datos?.resultado && (guia || decidir)) registrar({ clave: enlace, flujo, contexto, revision: guia ? null : revision,
      caso: datos.investigacion?.caso, resultado: datos.resultado, meta: datos.meta, supuesto: datos.supuesto,
      alternativas: datos.alternativas, ruta: datos.historial.map(h => h.elegida.titulo).join(" · ") });
  }, [datos, decidir, enlace, flujo, contexto, revision, guia, registrar]);

  const simulacion = (guia || (decidir && caso)) && <section id="contenido-decisiones" ref={principal} tabIndex={-1} className="lab lab-central">
    {consulta.error ? <><MensajeError {...consulta} recargar={recargar} />
      <a className="guia-enlace-caso" href={guia ? ruta("guia") : rutaAgentes(flujo, caso ? origen : {})} onClick={navegar}>Volver al inicio del caso</a></>
      : datos ? <>
        <div className="lab-controles">
          <span>{guia ? datos.resultado ? "Comparación de alternativas" : "Decisión " + (datos.historial.length + 1) + " de hasta 3"
            : TITULOS[flujo] + " · " + caso.entidad + " · " + dia(caso.corte) + ", " + hora(caso.corte)}</span>
          <Condiciones contexto={contexto} cambiar={valor => actualizar(valor, pasos)} />
        </div>
        <div className="lab-trabajo">
          <article className="panel lab-ficha" aria-label="Simulación de decisiones">
            {datos.etapa ? <Decidir datos={datos} elegir={elegir} /> :
              <Resultado comparar={!guia && opciones.via === "directa" && enlace.replace("vista=decisiones", "vista=comparar")}
                key={enlace} datos={datos} elegir={elegir} navegar={navegar} />}
          </article>
          <Expediente datos={datos} caso={caso} elegir={elegir} enlace={enlace} contexto={contexto} />
        </div>
      </> : <p role="status">Preparando el caso…</p>}
  </section>;

  if (guia) return <main className="lab">
    <header className="lab-cabecera">
      <div><p className="empresa">Caso guiado · Datos sintéticos</p>
        <h1>Ferretería Norte</h1>
        <p>Decide si contactar al cliente y qué puedes prometerle. Cada elección cambia el desenlace simulado.</p>
      </div>
    </header>
    {simulacion}
  </main>;

  return <>
    <section className="vista-agentes" id="contenido-agentes" ref={investigacion} tabIndex={-1}>
      {catalogo.error ? <MensajeError {...catalogo} recargar={recargar} /> :
        !grupo ? <p className="agente-carga" role="status">{fallo ? "Carga una corrida para investigar sus casos." :
          corrida && !revision ? "Reinicia el servicio del simulador para investigar los casos." : "Buscando casos de la corrida…"}</p> :
        !caso ? <div className="panel lab-vacio">
          <h2>{!cambio && elegido ? "Este hecho solo admite revisión" :
            cambio || query.has("id") ? "El caso pertenece a otra corrida" : "Sin casos compatibles en este período"}</h2>
          {!cambio && elegido ?
            <a className="boton primario" href={rutaAgentes(flujo, { id: elegido.id, revision })} onClick={navegar}>Volver al hecho</a> :
            <p>Elige otra corrida o usa la semana habitual con semilla 7 a partir del 23 de noviembre de 2026.</p>}
          <div className="lab-acciones"><button className="boton secundario" onClick={configurar}>Nueva corrida</button>
            {!!casos.length && <a className="boton primario" href={decidir && casos.some(c => c.proyectable) ? ruta(flujo) : rutaAgentes(flujo)} onClick={navegar}>Ver casos actuales</a>}</div>
        </div> :
        <Investigacion key={revision + caso.id} caso={caso} flujo={grupo} params={params} filtro={filtro} eventos={eventos}
          abrirDetalle={abrirDetalle} verMomento={verMomento} recargar={recargar} ir={ir} configurar={configurar}
          corrida={corrida} opciones={opciones} enCurso={decidir || revisar} resultado={decidir ? datos?.investigacion : datos} />}
      {caso && revisar && (consulta.error ? <MensajeError {...consulta} recargar={recargar} /> :
        !datos && <p role="status">Investigando el hecho…</p>)}
    </section>
    {simulacion}
  </>;
}

export function Evaluacion({ registro, navegar, revision, busqueda, ir }) {
  const query = new URLSearchParams(busqueda);
  const personal = query.get("seccion") === "rutas";
  const tecnologia = query.get("seccion") === "tecnologia";
  const muestra = query.get("muestra") === "reserva" ? "reserva" : "base";
  const peticion = useConsulta("evaluacion", tecnologia ? null : { muestra });
  const actual = registro.filter(item => !item.revision || item.revision === revision);
  return <main id="contenido-evaluacion" tabIndex={-1} className="lab">
    {tecnologia && <Tecnologia navegar={navegar} ir={ir} flujo={query.get("flujo")} />}
    {!tecnologia && <h1>Evaluación</h1>}
    <nav className="caso-pasos lab-pasos" aria-label="Tipo de evaluación">
      <a href={EVALUACION} onClick={navegar} aria-current={!personal && !tecnologia ? "page" : undefined}>Pruebas del sistema</a>
      <a href={EVALUACION + "&seccion=tecnologia"} onClick={navegar} aria-current={tecnologia ? "page" : undefined}>Tecnología</a>
      <a href={RUTAS} onClick={navegar} aria-current={personal ? "page" : undefined}>Mis decisiones ({actual.length})</a>
    </nav>
    {tecnologia ? null : !personal ? <>
      <p className="lab-muestras">
        <strong>{muestra === "base" ? "Desarrollo · 24 semanas" : "Validación · 48 semanas"}</strong>
        <a href={muestra === "base" ? EVALUACION + "&muestra=reserva" : EVALUACION} onClick={navegar}>
          {muestra === "base" ? "Ver validación de 48 semanas" : "Ver desarrollo de 24 semanas"}
        </a>
      </p>
      {peticion.error ? <MensajeError {...peticion} /> : peticion.datos ? <Medicion key={muestra} informe={peticion.datos} navegar={navegar} /> :
        <p role="status">Generando las semanas y verificando las investigaciones…</p>}
    </> :
    <section className="lab-resumen">
      <div className="lab-titulo"><div><h2>Resultados de esta sesión</h2>
        <p>Abre una ruta para comparar alternativas o cambiar una decisión.</p></div>
        {actual.length > 0 && <button className="boton secundario"
          onClick={() => guardarTraza({ id: "evaluacion", pruebas: peticion.datos, rutas: actual })}><Download size={16} /> Exportar resultados</button>}</div>
      {!actual.length ? <div className="panel lab-vacio"><h3>Aún no has completado una ruta</h3>
        <p>Cuando termines un caso, aquí verás sus plazos, importes y cantidades.</p>
        <a className="boton primario" href={ruta("guia")} onClick={navegar}>Empezar el caso guiado <ArrowRight size={17} /></a></div> :
        <><p className="lab-nota"><Check size={16} /> Metas cumplidas en {actual.filter(a => a.resultado.cumplida).length} de {actual.length} rutas exploradas. Se muestran las de la corrida actual y el caso guiado. Se guardan hasta 50 y se borran al recargar.</p>
          {actual.map(a => <a className="lab-fila" key={a.clave} href={a.clave} onClick={navegar}>
            <div><strong>{FLUJOS[a.flujo]} {a.caso?.entidad} · {a.contexto === "base" ? "Base" : "Adversas"}</strong>
              <p>{a.ruta}</p></div>
            <div><strong>{a.resultado.titulo} · {a.resultado.cumplida ? "Meta cumplida" : "Meta pendiente"}</strong>
              <p>{a.meta}</p>
              <p>{a.resultado.indicadores.map(m => m.nombre + " " + medida(m)).join(" · ")}</p></div>
            <ArrowUpRight size={18} aria-hidden="true" />
          </a>)}</>}
      <p className="lab-nota">Una proyección sintética no demuestra ahorro, recuperación ni retención atribuible en una empresa real.</p>
    </section>}
  </main>;
}
