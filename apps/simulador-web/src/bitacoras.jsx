import React, { useEffect, useRef, useState } from "react";
import { ArrowUp, CircleAlert, ClipboardList, Crosshair, TriangleAlert, Truck, Wallet, Warehouse, X } from "lucide-react";
import { FRENTES, dia, hora, pesos, subtitulo } from "./reproduccion.js";

const AREAS = {
  comercial: { nombre: "Comercial", tipo: "Pedidos y cotizaciones", Icono: ClipboardList },
  bodega: { nombre: "Bodega", tipo: "Compras, stock y recepciones", Icono: Warehouse },
  logistica: { nombre: "Despacho", tipo: "Salidas y entregas", Icono: Truck },
  cartera: { nombre: "Cartera", tipo: "Facturas y pagos", Icono: Wallet },
};
const RESUMEN = 3;
const NUMERO = new Intl.NumberFormat("es-CO");
const numero = (valor) => valor === undefined ? "—" : NUMERO.format(valor);

function Incremento({ aviso }) {
  return aviso && <span key={aviso.limite} className="parte-incremento" aria-hidden="true">+{numero(aviso.cantidad)}</span>;
}

export function ParteOperativo({ resumen, actividad, avisos, abrirDetalle, panelIncidencias }) {
  const { cantidades, enTransito, enRecepcion, metricas } = resumen;
  const activo = metricas.pedidos !== undefined;
  const bajos = metricas.bajos ?? 0;
  const entregas = metricas.entregas ?? 0;
  const filas = {
    comercial: [metricas.pedidos, "pedidos recibidos", ""],
    bodega: [
      activo ? cantidades.A + cantidades.B : undefined,
      "unidades disponibles",
      activo ? `${bajos} ${bajos === 1 ? "posición" : "posiciones"} con stock bajo` : "",
    ],
    logistica: [
      activo ? enTransito : undefined,
      "en tránsito",
      activo ? `${metricas.puntuales} de ${entregas} entregas a tiempo` : "",
    ],
    cartera: [metricas.pagos, "pagos verificados", ""],
  };

  return <section className="parte" aria-labelledby="titulo-parte">
    <header className="parte-titulo">
      <h3 id="titulo-parte">Estado al corte</h3>
      <p>Hasta la hora simulada</p>
    </header>
    <div className="parte-frentes">
      {FRENTES.map((frente) => {
        const { nombre, Icono } = AREAS[frente];
        const [valor, unidad, nota] = filas[frente];
        return <a className="parte-frente" key={frente} href={`#bitacora-${frente}`}>
          <span><Icono size={16} strokeWidth={1.6} />{nombre}</span>
          <strong>{numero(valor)}{frente !== "bodega" && <Incremento aviso={avisos.entradas[frente]} />}</strong>
          <small>{unidad}</small>
          {nota && <small className="parte-nota">
            {frente === "bodega" && <span className="parte-recepcion">{numero(enRecepcion)} OC por recibir<Incremento aviso={avisos.entradas.bodega} /></span>}
            {nota}
          </small>}
        </a>;
      })}
    </div>
    <section ref={panelIncidencias} className="parte-incidencias" aria-labelledby="titulo-incidencias">
      <header>
        <CircleAlert size={16} strokeWidth={1.6} aria-hidden="true" />
        <h4 id="titulo-incidencias">Incidencias del día</h4>
        <strong>{numero(actividad.incidencias)}</strong>
      </header>
      {actividad.incidencias > 0 ? <ol className="incidencias-lista">
        {actividad.hechosConIncidencias.map((evento) => <li key={evento.id_evento}>
          <button type="button" className={`incidencia${avisos.incidencias.has(evento.id_evento) ? " incidencia-nueva" : ""}`}
            onClick={() => abrirDetalle(evento)}>
            <time dateTime={evento.disponible_en}>{hora(evento.tiempo)}</time>
            <span><strong>{evento.titulo}</strong><small>{AREAS[evento.frente].nombre} · {evento.entidad_id}</small></span>
          </button>
        </li>)}
      </ol> : <p className="incidencias-vacias">Sin incidencias a esta hora</p>}
    </section>
  </section>;
}

function Bitacora({ frente, datos, soloIncidencias, abrirDetalle }) {
  const [expandida, expandir] = useState(false);
  const { nombre, tipo, Icono } = AREAS[frente];
  const eventos = soloIncidencias ? datos.eventos.filter((evento) => evento.incidencia) : datos.eventos;
  const visibles = expandida || soloIncidencias ? eventos : eventos.slice(0, RESUMEN);
  const region = `hechos-${frente}`;

  return <article id={`bitacora-${frente}`} className="bitacora" aria-labelledby={`titulo-${frente}`} tabIndex={-1}>
    <header className="bitacora-titulo">
      <span className="bitacora-icono"><Icono size={16} strokeWidth={1.6} /></span>
      <div><h3 id={`titulo-${frente}`}>{nombre}</h3><p>{tipo}</p></div>
      <span className="bitacora-contador">{numero(eventos.length)} {eventos.length === 1 ? "hecho" : "hechos"}</span>
    </header>
    {visibles.length ? <ol className="bitacora-hechos" id={region}>
      {visibles.map((evento) => <li key={evento.id_evento}>
        <button type="button" className="hecho" onClick={() => abrirDetalle(evento)}>
          <time dateTime={evento.disponible_en}>{hora(evento.tiempo)}</time>
          <span className="hecho-texto"><strong>{evento.titulo}</strong><small>{subtitulo(evento)}</small></span>
          {evento.incidencia && <span className="hecho-incidencia" title="Incidencia" role="img" aria-label="Incidencia"><TriangleAlert size={16} strokeWidth={1.6} /></span>}
        </button>
      </li>)}
    </ol> : <p className="bitacora-vacia">{soloIncidencias ? "Sin incidencias en este frente" : "Sin hechos registrados a esta hora"}</p>}
    {!soloIncidencias && eventos.length > RESUMEN && <button type="button" className="bitacora-expandir"
      aria-expanded={expandida} aria-controls={region} onClick={() => expandir(!expandida)}>
      {expandida ? "Ver solo los recientes" : `Ver los ${numero(eventos.length)} hechos`}
    </button>}
  </article>;
}

export function Bitacoras({ actividad, diaActivo, soloIncidencias, filtrar, abrirDetalle }) {
  return <section id="actividad-corrida" className="bitacoras" aria-labelledby="titulo-bitacoras" tabIndex={-1}>
    <header className="bitacoras-cabecera">
      <div><h2 id="titulo-bitacoras">Bitácoras por frente</h2>
        <p>{diaActivo ? dia(diaActivo) : "Sin corrida activa"}</p></div>
      <div className="bitacoras-acciones">
        <label className="filtro-incidencias"><input type="checkbox" checked={soloIncidencias} onChange={(evento) => filtrar(evento.target.checked)} /> Solo incidencias</label>
        <a className="boton secundario" href="#planta"><ArrowUp size={16} aria-hidden="true" /> Volver a la planta</a>
      </div>
    </header>
    <div className="bitacoras-lista">
      {FRENTES.map((frente) => <Bitacora key={`${diaActivo}-${frente}`} frente={frente}
        datos={actividad.frentes[frente]} soloIncidencias={soloIncidencias} abrirDetalle={abrirDetalle} />)}
    </div>
  </section>;
}

function evidenciaDe(datos) {
  const valores = [
    ["Pedido", datos.pedido_id],
    ["Cliente", datos.cliente],
    ["Producto", datos.sku],
    ["Unidades", Number.isFinite(datos.cantidad) ? numero(datos.cantidad) : null],
    ["Unidades pendientes", Number.isFinite(datos.pendientes) ? numero(datos.pendientes) : null],
    ["Stock disponible", Number.isFinite(datos.disponible) ? numero(datos.disponible) : null],
    ["Importe", Number.isFinite(datos.importe_cop) ? pesos(datos.importe_cop) : null],
    ["Neto facturado", Number.isFinite(datos.neto_cop) ? pesos(datos.neto_cop) : null],
    ["Precio unitario", Number.isFinite(datos.precio_unitario_cop) ? pesos(datos.precio_unitario_cop) : null],
    ["Precio de lista unitario", Number.isFinite(datos.lista_unitaria_cop) ? pesos(datos.lista_unitaria_cop) : null],
    ["Costo unitario", Number.isFinite(datos.costo_unitario_cop) ? pesos(datos.costo_unitario_cop) : null],
    ["Descuento", Number.isFinite(datos.descuento_pct) ? `${numero(datos.descuento_pct)} %` : null],
    ["Días de mora", Number.isFinite(datos.dias_mora) ? numero(datos.dias_mora) : null],
    ["Saldo pendiente", Number.isFinite(datos.saldo_cop) ? pesos(datos.saldo_cop) : null],
  ];
  return valores.filter(([, valor]) => valor !== null && valor !== undefined);
}

export function DetalleHecho({ evento, cerrar, ubicar }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialogo = ref.current;
    if (evento && !dialogo.open) dialogo.showModal();
    if (!evento && dialogo.open) dialogo.close();
  }, [evento]);
  return <dialog ref={ref} className="configuracion detalle-hecho" aria-labelledby="titulo-hecho" onCancel={cerrar}>
    {evento && <>
      <header>
        <div><p>{AREAS[evento.frente].nombre}{evento.incidencia ? " · Incidencia" : ""}</p>
          <h2 id="titulo-hecho">{evento.titulo}</h2>
          <p>{subtitulo(evento)}</p></div>
        <button className="boton-icono" type="button" onClick={cerrar} autoFocus aria-label="Cerrar detalle"><X size={16} strokeWidth={1.6} /></button>
      </header>
      <dl className="detalle-datos">
        {evidenciaDe(evento.datos).map(([texto, valor]) => <div key={texto}><dt>{texto}</dt><dd>{valor}</dd></div>)}
        <div><dt>Fuente</dt><dd>{evento.fuente.replaceAll("_", " ")}</dd></div>
        <div><dt>Ocurrió</dt><dd>{dia(evento.ocurrio_en)} · {hora(evento.ocurrio_en)}</dd></div>
        <div><dt>Conocido</dt><dd>{dia(evento.conocido_en)} · {hora(evento.conocido_en)}</dd></div>
        <div><dt>Disponible</dt><dd>{dia(evento.disponible_en)} · {hora(evento.disponible_en)}</dd></div>
      </dl>
      <footer><button className="boton secundario" type="button" onClick={() => ubicar(evento)}><Crosshair size={16} strokeWidth={1.6} /> Ver en planta</button></footer>
    </>}
  </dialog>;
}
