import { pesos } from "./reproduccion.js";

const extras = {
  contacto_realizado: "Contacto de Comercial", sin_respuesta: "Sin respuesta al contacto",
  pausa_revisada: "Pausa revisada", perdida_revisada: "Gerencia registra el acuse",
  adelanto_cancelado: "Sin unidades para adelantar", oferta_retirada: "Retirada la versión 1",
  oferta_rechazada: "El cliente rechaza la versión 2", neto_aprobado: "Neto de prueba aprobado",
  fin_prueba: "Fin de la prueba de precio", volumen_reducido: "El cliente reduce el volumen",
};

export function describir({ tipo, datos, titulo }) {
  if (tipo === "decision_registrada") return datos.accion;
  if (tipo === "recepcion_registrada") return (datos.flete_cop ? "Adelanto" : "Recepción") + " de " + datos.cantidad + " uds.";
  if (tipo === "cotizacion_enviada") return "Oferta v" + datos.version + " · " + datos.descuento_pct + " % de descuento · " + pesos(datos.precio_unitario_cop) + "/ud. antes del descuento";
  if (tipo === "venta_facturada") return titulo + " · " + pesos(datos.neto_cop) + " netos";
  if (tipo === "solicitud_recibida" && datos.por_contacto) return "Solicitud tras el contacto";
  return extras[tipo] || titulo || tipo;
}

export function seguir(corrida, caso) {
  const { flujo, entidad } = caso;
  const origen = corrida.eventos.find(e => e.id_evento === caso.hecho_id);
  const ids = new Set([entidad]);
  const hitos = [];
  for (let i = origen.orden; i < corrida.eventos.length; i++) {
    const e = corrida.eventos[i];
    const d = e.datos;
    if (flujo === "fuga" && d.cliente === entidad && e.tipo === "solicitud_recibida") ids.add(e.entidad_id);
    if (flujo === "margen" && d.sku === origen.datos.sku && ["cotizacion_enviada", "venta_facturada"].includes(e.tipo)) ids.add(e.entidad_id);
    if (["descuentos", "fuga", "margen"].includes(flujo) && ids.has(d.pedido_id)) ids.add(e.entidad_id);
    if (e !== origen && !ids.has(e.entidad_id)) continue;
    if (["bajo-costo", "margen"].includes(flujo) && e.tipo.startsWith("pago_")) continue;
    hitos.push(e);
  }
  return hitos;
}

export function balance(flujo, hechos) {
  if (!hechos.length) return ["Sin señal todavía", "Historia compartida"];
  const de = tipo => hechos.filter(e => e.tipo === tipo);
  const sumar = (lista, fn) => lista.reduce((total, e) => total + fn(e.datos), 0);
  const d = hechos[0].datos;
  const ventas = de("venta_facturada").filter(e => e !== hechos[0]);
  const neto = sumar(ventas, v => v.neto_cop);
  switch (flujo) {
    case "stock": {
      const entradas = de("recepcion_registrada").filter(e => e !== hechos[0]);
      const faltan = d.pendientes - sumar(entradas, r => r.cantidad);
      return [faltan + " uds. pendientes", pesos(sumar(entradas, r => r.flete_cop || 0)) + " de flete extra", faltan];
    }
    case "mora": {
      const pago = de("pago_verificado").at(-1);
      const saldo = pago?.datos.saldo_cop ?? d.saldo_cop;
      return [pesos(saldo) + " pendientes",
        pago ? "Pago verificado" : de("pago_informado").length ? "Aviso sin verificar" : "Sin verificación", saldo];
    }
    case "fuga": {
      const n = de("solicitud_recibida").length;
      return [n + (n === 1 ? " solicitud" : " solicitudes"),
        "Contactos · " + de("contacto_realizado").length + " · Facturas · " + ventas.length, n];
    }
    case "descuentos":
      return [pesos(neto) + " facturados netos", de("pedido_entregado").length ? "Pedido entregado" :
        de("cotizacion_aceptada").length ? "Oferta aceptada" : "Sin aceptación", neto];
    case "margen": {
      const margen = neto - sumar(ventas, v => v.costo_unitario_cop * v.cantidad);
      return [pesos(margen) + " de margen bruto", sumar(ventas, v => v.cantidad) + " uds. facturadas del producto después de la señal", margen];
    }
    case "bajo-costo": {
      const acuse = de("perdida_revisada").length;
      return [acuse ? "Revisión confirmada" : "Sin acuse", pesos(d.costo_unitario_cop * d.cantidad - d.neto_cop) + " de pérdida registrada", acuse];
    }
  }
}

export function diferencia(flujo, [normal, asistida], final) {
  if (!normal.length || !asistida.length) return "Historia común hasta la decisión.";
  const delta = asistida.at(-1).valor - normal.at(-1).valor;
  if (flujo === "bajo-costo" && delta) return "Gerencia registró el acuse. El resultado de la factura permanece igual.";
  if (delta) {
    const unidad = { stock: "unidades pendientes", mora: "de saldo pendiente", fuga: "solicitudes",
      descuentos: "de facturación neta", margen: "de margen bruto" }[flujo];
    const cantidad = ["stock", "fuga"].includes(flujo) ? Math.abs(delta) : pesos(Math.abs(delta));
    return "Diferencia con Centinel · " + (delta > 0 ? "+" : "−") + cantidad + " " + (unidad === "solicitudes" && Math.abs(delta) === 1 ? "solicitud" : unidad);
  }
  if (["mora", "stock"].includes(flujo) && normal.at(-1).valor === 0) {
    const minutos = Math.round((normal.find(p => !p.valor).tiempo - asistida.find(p => !p.valor).tiempo) / 60000);
    const cierre = flujo === "mora" ? "Pago verificado" : "Orden completada";
    if (!minutos) return cierre + " a la misma hora en ambas plantas.";
    const t = Math.abs(minutos);
    return cierre + " " + (t >= 60 ? Math.floor(t / 60) + " h " : "") + (t % 60) + " min " + (minutos > 0 ? "antes" : "después") + " con Centinel.";
  }
  return final ? "Las dos plantas cierran con el mismo indicador. Revisa los hitos para ver el recorrido." :
    "El indicador coincide a esta hora. Avanza al siguiente hito para seguir el caso.";
}

