import { prepararSeguimiento } from "./seguimiento.js";

export const MINUTO = 60_000;
export const DIA = 24 * 60 * MINUTO;
const zonaHoraria = "America/Bogota";

const CATALOGO = {
  solicitud_recibida: ["Pedido recibido", "comercial"],
  cotizacion_enviada: ["Cotización enviada", "comercial"],
  cotizacion_aceptada: ["Cotización aceptada", "comercial"],
  cotizacion_vencida: ["Cotización vencida", "comercial"],
  revision_solicitada: ["Descuento en revisión", "comercial"],
  revision_resuelta: ["Revisión comercial resuelta", "comercial"],
  pedido_confirmado: ["Pedido confirmado", "comercial"],
  confirmacion_pendiente: ["Confirmación pendiente", "comercial", true],
  pedido_despachado: ["Camión despachado", "logistica"],
  pedido_entregado: ["Pedido entregado", "logistica"],
  entrega_atrasada: ["Entrega fuera de plazo", "logistica", true],
  despacho_pendiente: ["Despacho pendiente", "logistica", true],
  ventana_vencida: ["Ventana de entrega vencida", "logistica", true],
  oc_emitida: ["Orden de compra emitida", "bodega"],
  oc_vencida: ["Orden de compra vencida", "bodega", true],
  stock_bajo_umbral: ["Stock bajo el umbral", "bodega", true],
  recepcion_registrada: ["Recepción en bodega", "bodega"],
  venta_facturada: ["Venta facturada", "cartera"],
  pago_informado: ["Pago informado", "cartera"],
  pago_verificado: ["Pago verificado", "cartera"],
  factura_vencida: ["Factura vencida", "cartera", true],
  tramo_mora_alcanzado: ["Nuevo tramo de mora", "cartera", true],
  bloqueo_despacho_aplicado: ["Bloqueo de despacho", "cartera", true],
  bloqueo_despacho_levantado: ["Bloqueo levantado", "cartera"],
  costo_actualizado: ["Costo actualizado", "comercial"],
  lista_actualizada: ["Lista de precios actualizada", "comercial"],
};
export const FRENTES = ["comercial", "bodega", "logistica", "cartera"];

const FORMATO_HORA = new Intl.DateTimeFormat("es-CO", { timeZone: zonaHoraria, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const FORMATO_DIA = new Intl.DateTimeFormat("es-CO", { timeZone: zonaHoraria, weekday: "short", day: "2-digit", month: "short" });
const FECHA_CORTA = new Intl.DateTimeFormat("es-CO", { timeZone: zonaHoraria, day: "2-digit", month: "2-digit" });
const FORMATO_COP = new Intl.NumberFormat("es-CO", { style: "currency", currency: "COP", maximumFractionDigits: 0 });

export const hora = (fecha) => FORMATO_HORA.format(new Date(fecha));
export const diaCorto = (fecha) => FECHA_CORTA.format(new Date(fecha));
export const dia = (fecha) => {
  const texto = FORMATO_DIA.format(new Date(fecha)).replaceAll(".", "");
  return texto.charAt(0).toLocaleUpperCase("es-CO") + texto.slice(1);
};
export const pesos = (cantidad) => FORMATO_COP.format(cantidad);

export function catalogar(evento) {
  const base = CATALOGO[evento.tipo];
  const { datos } = evento;
  if (!base) return null;
  const [titulo, frente, incidencia = false] = base;
  if (evento.tipo === "venta_facturada" && datos.neto_cop < datos.costo_unitario_cop * datos.cantidad) {
    return { titulo: "Venta bajo costo", frente, incidencia: true };
  }
  if (evento.tipo === "cotizacion_enviada" && evento.fuente === "canal_externo" && !datos.autorizacion) {
    return { titulo: "Cotización fuera de revisión", frente, incidencia: true };
  }
  if (evento.tipo === "pedido_entregado" && !datos.a_tiempo) {
    return { titulo: "Pedido entregado con demora", frente, incidencia: true };
  }
  if (evento.tipo === "confirmacion_pendiente" && datos.motivo === "stock") {
    return { titulo: "Pedido pendiente por stock", frente: "bodega", incidencia };
  }
  if (evento.tipo === "confirmacion_pendiente" && datos.motivo === "condicion_financiera") {
    return { titulo: "Pedido pendiente por condición financiera", frente: "cartera", incidencia };
  }
  return { titulo, frente, incidencia };
}

export function preparar(datos) {
  const eventos = datos.eventos.map((evento, orden) => ({
    ...evento, ...catalogar(evento), tiempo: Date.parse(evento.disponible_en), orden,
  }));
  return {
    inicio: Date.parse(datos.inicio),
    fin: Date.parse(datos.fin),
    revisionAgentes: datos.revision_agentes,
    historialSolicitudes: datos.historial_solicitudes ?? {},
    seguimiento: prepararSeguimiento(datos.seguimiento ?? []),
    eventos,
    ...indexarCortes(datos.estado_inicial ?? {}, eventos),
  };
}

export function indiceHasta(eventos, tiempo) {
  let bajo = 0;
  let alto = eventos.length;
  while (bajo < alto) {
    const medio = (bajo + alto) >>> 1;
    if (eventos[medio].tiempo <= tiempo) bajo = medio + 1;
    else alto = medio;
  }
  return bajo;
}

function indexarCortes(inicial, eventos) {
  const stock = { ...inicial.stock };
  const transito = new Set(Object.keys(inicial.transito ?? {}));
  const recepciones = new Set(Object.keys(inicial.recepciones ?? {}));
  const metricas = { pedidos: 0, entregas: 0, puntuales: 0, pagos: 0, incidencias: 0, bajos: 0 };
  const cantidades = { A: 0, B: 0 };
  for (const [clave, disponible] of Object.entries(stock)) {
    const bodega = clave.split(":")[1];
    cantidades[bodega] = (cantidades[bodega] ?? 0) + disponible;
    if (disponible <= 36) metricas.bajos++;
  }
  const estado = () => ({
    metricas: { ...metricas }, cantidades: { ...cantidades },
    enTransito: transito.size, enRecepcion: recepciones.size,
  });
  const cortes = [estado()];
  const actividad = [];
  const indicesActividad = new Uint32Array(eventos.length + 1);
  for (const evento of eventos) {
    const { datos, entidad_id: id, tipo } = evento;
    let cambio = false;
    if (Number.isFinite(datos.disponible) && datos.sku && datos.bodega) {
      const { sku, bodega, disponible } = datos;
      const clave = `${sku}:${bodega}`;
      const anterior = stock[clave];
      if (disponible !== anterior) {
        cantidades[bodega] = (cantidades[bodega] ?? 0) + disponible - (anterior ?? 0);
        metricas.bajos += Number(disponible <= 36) - Number(anterior <= 36);
        stock[clave] = disponible;
        cambio = true;
      }
    }
    switch (tipo) {
      case "solicitud_recibida":
        metricas.pedidos++;
        cambio = true;
        break;
      case "pago_verificado":
        metricas.pagos++;
        cambio = true;
        break;
      case "pedido_despachado":
        cambio = !transito.has(id) || cambio;
        transito.add(id);
        break;
      case "oc_emitida":
        cambio = !recepciones.has(id) || cambio;
        recepciones.add(id);
        break;
      case "recepcion_registrada":
        if (datos.pendientes === 0) cambio = recepciones.delete(id) || cambio;
        break;
      case "pedido_entregado":
        transito.delete(id);
        metricas.entregas++;
        if (datos.a_tiempo) metricas.puntuales++;
        cambio = true;
        break;
    }
    if (evento.incidencia) {
      metricas.incidencias++;
      cambio = true;
    }
    if (evento.frente) actividad.push(evento);
    indicesActividad[cortes.length] = actividad.length;
    cortes.push(cambio ? estado() : cortes.at(-1));
  }
  return { cortes, actividad, indicesActividad };
}

export function observar(corrida, limite, inicioActividad = corrida.inicio) {
  const desde = indiceHasta(corrida.actividad, inicioActividad - 1);
  return {
    ...corrida.cortes[limite],
    actividad: corrida.actividad.slice(desde, corrida.indicesActividad[limite]),
  };
}

export function agruparActividad(actividad, inicioDia) {
  const frentes = Object.fromEntries(FRENTES.map((frente) => [frente, { eventos: [], incidencias: 0 }]));
  const hechosConIncidencias = [];
  for (let i = actividad.length - 1; i >= 0; i--) {
    const evento = actividad[i];
    if (evento.tiempo < inicioDia) break;
    const frente = frentes[evento.frente];
    frente.eventos.push(evento);
    if (evento.incidencia) {
      frente.incidencias++;
      hechosConIncidencias.push(evento);
    }
  }
  return { frentes, incidencias: hechosConIncidencias.length, hechosConIncidencias };
}

const ENTRADAS = {
  solicitud_recibida: "comercial",
  oc_emitida: "bodega",
  pedido_despachado: "logistica",
  pago_verificado: "cartera",
};

export function cambiosDeReproduccion(eventos, desde, hasta) {
  const entradas = {};
  const zonas = {};
  const incidencias = new Set();
  for (let i = desde; i < hasta; i++) {
    const evento = eventos[i];
    if (!evento.frente) continue;
    const entrada = ENTRADAS[evento.tipo];
    if (entrada) entradas[entrada] = (entradas[entrada] ?? 0) + 1;
    const zona = zonaDe(evento);
    zonas[zona] = Boolean(zonas[zona] || evento.incidencia);
    if (evento.incidencia) incidencias.add(evento.id_evento);
  }
  return { entradas, zonas, incidencias };
}

export function subtitulo(evento) {
  const { datos, zona, entidad_id: id } = evento;
  const partes = [id];
  if (zona) partes.push(`Bodega ${zona}`);
  if (datos.sku) partes.push(datos.sku);
  if (datos.cantidad) partes.push(`${datos.cantidad} uds.`);
  else if (datos.importe_cop) partes.push(pesos(datos.importe_cop));
  return partes.join(" · ");
}

export function zonaDe(evento) {
  if (evento.frente === "logistica") return "ruta";
  return evento.zona || "planta";
}

export function focoDe(evento) {
  return evento.tipo === "recepcion_registrada" ? "recepcion" : zonaDe(evento);
}
