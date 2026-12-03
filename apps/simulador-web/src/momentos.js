import { DIA, MINUTO, dia, focoDe, hora, pesos } from "./reproduccion.js";

const DIAS = new Intl.NumberFormat("es-CO", { maximumFractionDigits: 1 });
const porSolicitud = (evento) => Date.parse(evento.ocurrio_en);

function registrarSolicitud(historial, cliente, tiempo) {
  if (!cliente || !Number.isFinite(tiempo)) return;
  const fechas = historial.get(cliente) ?? [];
  if (fechas.includes(tiempo)) return;
  historial.set(cliente, [...fechas, tiempo].sort((a, b) => a - b).slice(-6));
}

function observarSilencios(historial, corte, guardar) {
  for (const [cliente, fechas] of historial) {
    if (fechas.length < 4) continue;
    const intervalos = fechas.slice(1).map((fecha, i) => fecha - fechas[i]).sort((a, b) => a - b);
    const medio = Math.floor(intervalos.length / 2);
    const habitual = (intervalos[medio] + intervalos[Math.ceil(intervalos.length / 2) - 1]) / 2;
    const ultimo = fechas.at(-1);
    const espera = corte.tiempo - ultimo;
    if (espera < Math.max(habitual * 2, 2 * DIA)) continue;
    const frecuencia = habitual < DIA ? `${DIAS.format(habitual / (60 * MINUTO))} h` : `${DIAS.format(habitual / DIA)} días`;
    guardar("fuga", cliente, corte, `${cliente} acumula ${DIAS.format(espera / DIA)} días sin pedidos`,
      `Intervalo habitual reciente: ${frecuencia}. Último pedido: ${dia(ultimo)}, ${hora(ultimo)}. La causa sigue abierta.`);
  }
}

export function momentosDeCorrida(corrida) {
  const momentos = Object.fromEntries(["fuga", "margen", "mora", "stock", "descuentos", "bajo-costo"].map((id) => [id, new Map()]));
  const guardar = (caso, variante, evento, titulo, descripcion) => {
    if (momentos[caso].has(variante)) return;
    momentos[caso].set(variante, {
      id: `${variante}-${evento.id_evento}`,
      titulo, descripcion, tiempo: evento.tiempo, orden: evento.orden, zona: focoDe(evento),
      evento: evento.frente ? evento : null,
    });
  };
  const historial = new Map();
  for (const [cliente, fechas] of Object.entries(corrida.historialSolicitudes)) {
    for (const fecha of fechas) registrarSolicitud(historial, cliente, Date.parse(fecha));
  }
  const costos = new Map();
  const ajustadas = new Set();
  const ordenesVencidas = new Set();
  const fueraDeRevision = new Map();
  const ofertaDe = (id) => {
    const oferta = fueraDeRevision.get(id);
    guardar("descuentos", id, oferta, "Oferta enviada sin revisión",
      `${id} · El canal externo ofreció un ${oferta.datos.descuento_pct} % de descuento.`);
  };
  for (const evento of corrida.eventos) {
    const { tipo, datos, entidad_id: id } = evento;
    switch (tipo) {
      case "solicitud_recibida":
        registrarSolicitud(historial, datos.cliente, porSolicitud(evento));
        break;
      case "corte_operativo":
        observarSilencios(historial, evento, guardar);
        break;
      case "costo_actualizado":
        costos.set(id, datos.costo_unitario_cop);
        ajustadas.delete(id);
        guardar("margen", "costo", evento, "Cambio de costo del proveedor",
          `${id} · Nuevo costo unitario de ${pesos(datos.costo_unitario_cop)}.`);
        break;
      case "lista_actualizada":
        ajustadas.add(id);
        if (costos.has(id)) guardar("margen", "lista", evento, "Comercial actualiza la lista",
          `${id} · Nuevo precio de lista de ${pesos(datos.lista_unitaria_cop)}.`);
        break;
      case "cotizacion_enviada":
        if (evento.incidencia) fueraDeRevision.set(id, evento);
        break;
      case "venta_facturada": {
        const costo = datos.costo_unitario_cop * datos.cantidad;
        if (datos.neto_cop < costo) guardar("bajo-costo", "perdida", evento, "La venta se factura con pérdida",
          `${id} · Pérdida de ${pesos(costo - datos.neto_cop)} en ${datos.cantidad} unidades de ${datos.sku}.`);
        if (!momentos.descuentos.has("factura") && fueraDeRevision.has(datos.pedido_id)) {
          ofertaDe(datos.pedido_id);
          guardar("descuentos", "factura", evento, "La oferta llega a facturación",
            `${datos.pedido_id} · La factura registra un ${datos.descuento_pct} % de descuento.`);
        }
        if (costos.get(datos.sku) === datos.costo_unitario_cop && !ajustadas.has(datos.sku)) {
          guardar("margen", "factura", evento, "Venta entre el cambio de costo y la revisión de lista",
            `${datos.sku} · Resultado neto después del costo de las unidades: ${pesos(datos.neto_cop - costo)}.`);
        }
        break;
      }
      case "cotizacion_vencida":
        if (!momentos.descuentos.has("vencida") && fueraDeRevision.has(id)) {
          ofertaDe(id);
          guardar("descuentos", "vencida", evento, "La cotización vence",
            `${id} · Venció después del envío por el canal externo.`);
        }
        break;
      case "oc_vencida":
        ordenesVencidas.add(id);
        guardar("stock", "oc", evento, "Vence una orden de reposición",
          `${id} · Quedan ${datos.pendientes} unidades de ${datos.sku} por recibir.`);
        break;
      case "recepcion_registrada":
        if (datos.pendientes > 0) {
          guardar("stock", "parcial", evento, "Recepción parcial en el muelle",
            `${id} · Llegan ${datos.cantidad} unidades de ${datos.sku} y quedan ${datos.pendientes} pendientes.`);
        } else if (ordenesVencidas.has(id)) {
          guardar("stock", "saldo", evento, "Bodega recibe el saldo",
            `${id} · Se registran las últimas ${datos.cantidad} unidades de ${datos.sku}.`);
        }
        break;
      case "confirmacion_pendiente":
        if (datos.motivo === "stock") guardar("stock", "pedido", evento, "Un pedido queda pendiente por stock",
          `${id} · Había ${datos.disponible} unidades disponibles al confirmar.`);
        if (datos.motivo === "condicion_financiera") guardar("mora", "pedido", evento, "Un pedido espera por condición financiera",
          `${id} · Comercial registra la restricción en la confirmación.`);
        break;
      case "factura_vencida":
        guardar("mora", "vencimiento", evento, "Una factura alcanza su vencimiento",
          `${datos.cliente} · Saldo pendiente de ${pesos(datos.saldo_cop)}.`);
        break;
      case "tramo_mora_alcanzado":
        guardar("mora", datos.dias_mora, evento, `La factura alcanza ${datos.dias_mora} días de mora`,
          `${datos.cliente} · Saldo pendiente de ${pesos(datos.saldo_cop)}.`);
        break;
      case "bloqueo_despacho_aplicado":
        guardar("mora", "bloqueo", evento, "Cartera aplica un bloqueo de despacho", `${id} · Factura ${datos.factura_id}.`);
        break;
      case "pago_verificado":
        if (momentos.mora.get("bloqueo")?.evento.datos.factura_id === id) {
          guardar("mora", "pago", evento, "Cartera verifica el pago de la factura",
            `${id} · Pago de ${pesos(datos.importe_cop)} verificado. El levantamiento requiere su propio registro.`);
        }
        break;
      case "bloqueo_despacho_levantado":
        if (momentos.mora.get("bloqueo")?.evento.entidad_id === id) {
          guardar("mora", "levantado", evento, "Dirección Financiera levanta el bloqueo", id);
        }
        break;
    }
  }
  if (!momentos.descuentos.size && fueraDeRevision.size) ofertaDe(fueraDeRevision.keys().next().value);

  // Priorizar manifestaciones distintas y conservar el orden del enrutador dentro de cada lote.
  const prioridad = {
    stock: ["parcial", "pedido", "saldo", "oc"],
    mora: ["bloqueo", "pago", "levantado", 61, 31, "pedido", 16, "vencimiento"],
  };
  return Object.fromEntries(Object.entries(momentos).map(([caso, resultados]) => {
    const orden = prioridad[caso] ?? [...resultados.keys()];
    return [caso, orden.map((variante) => resultados.get(variante)).filter(Boolean).slice(0, 4)
      .sort((a, b) => a.orden - b.orden)];
  }));
}
