import React, { useEffect, useRef } from "react";
import { rutaAgentes } from "./agentes.jsx";
import {
  ArrowLeft, ArrowRight, Boxes, CheckCircle2, Crosshair, GitBranch, ReceiptText, Route, Tag,
  TrendingDown, TriangleAlert, UserRoundMinus, Wallet,
} from "lucide-react";
import { dia, hora } from "./reproduccion.js";
import "./escenarios.css";

export const RUTA_ESCENARIOS = "/?vista=escenarios";
const rutaCaso = (id) => `${RUTA_ESCENARIOS}#caso-${id}`;

const CASOS = [
  {
    id: "fuga",
    titulo: "Fuga de clientes (churn)",
    icono: UserRoundMinus,
    resumen: "Un comprador habitual deja de hacer pedidos. La pausa puede coincidir con problemas de pago, stock o entrega.",
    causa: "Las compras se frenan frente al ritmo habitual. En el ejemplo guiado, se abre un caso cuando un cliente que compraba cada semana llega a 22 días sin comprar.",
    pista: "En Planta, compara las fechas de los pedidos en Comercial. Para investigar, cruza Cartera, Bodega y Despacho para el mismo cliente, producto y período. Contrasta las pistas con lo que cuente el cliente.",
    ejemplo: "Ferretería Norte deja de comprar y, al contactarla, pide 20 unidades para una fecha concreta. Cartera confirma que tiene 44 días de mora, así que la oferta debe ser de contado. Aunque el cliente acepte, Comercial necesita stock disponible y una ruta viable para comprometer la entrega.",
    normal: ["El cliente compra con regularidad", "Se acerca su fecha habitual", "Entra un nuevo pedido", "Continúa el ritmo de compra"],
    problema: ["Falta una compra esperada", "La pausa supera el ritmo habitual", "Se revisan pedidos, pagos y entregas", "Comercial decide si observar o contactar"],
    decision: "¿Qué pudo frenar la compra?",
    rutas: [
      { titulo: "Restricción de pago", texto: "Una factura vencida pudo limitar el crédito. Cartera confirma la condición y Comercial pregunta si el cliente puede comprar de contado.", caso: "mora" },
      { titulo: "Faltante o entrega fallida", texto: "Compras y Bodega verifican el producto y las unidades. Despacho revisa la entrega. Comercial contrasta si otra fecha o un sustituto servirían.", caso: "stock" },
      { titulo: "Causa abierta", texto: "Si falta información o los registros no aclaran la pausa, Comercial pregunta por cambios de necesidad, calendario o canal de compra. Puede dejar el caso en observación." },
    ],
    seguimiento: {
      titulo: "Si el cliente sigue interesado",
      pasos: ["El cliente confirma cantidad y plazo", "Comercial revisa pago, precio y descuento", "Con aceptación, stock y ruta se confirma", "Se registra la entrega y se comprueba la recompra"],
      nota: "Si falta respaldo o vence el plazo, Comercial puede informar y acordar otra fecha. Una recompra cierra la señal de ausencia. Su causa y el efecto del contacto pueden seguir abiertos.",
      casos: ["descuentos", "mora", "stock"],
    },
  },
  {
    id: "margen",
    titulo: "Erosión del margen",
    icono: TrendingDown,
    resumen: "Sube el costo de un producto, pero el precio de venta tarda en cambiar y deja menos ganancia.",
    causa: "El proveedor sube el costo y la lista de precios tarda en actualizarse. Las ventas que se facturan en ese intervalo pueden dejar menos ganancia.",
    pista: "Cruza el cambio de costo y la actualización de lista en Comercial con las facturas de Cartera. Compara costo y precio después del descuento para el mismo producto.",
    ejemplo: "Un producto se vende a 100.000 COP antes de impuestos. Si su costo sube de 80.000 a 95.000 COP, la ganancia baja de 20.000 a 5.000 COP por unidad. Con un descuento del 10 %, esa misma venta deja una pérdida de 5.000 COP.",
    normal: ["El costo y la lista están al día", "Se cotiza el producto", "Se aplica el descuento", "La venta cubre el costo y deja margen"],
    problema: ["Sube el costo del proveedor", "Sigue vigente el precio anterior", "Se factura con el costo nuevo", "Se reduce la ganancia de la venta"],
    decision: "¿Cuánto cubre el importe neto?",
    rutas: [
      { titulo: "Cubre el costo con menos margen", texto: "La ganancia se reduce y puede llegar a cero. Revisa cuándo cambió la lista y qué descuentos se aplicaron durante la demora.", caso: "descuentos" },
      { titulo: "Queda por debajo del costo", texto: "El alza y un descuento pueden contribuir a la pérdida de una misma factura. Registra el impacto una sola vez.", caso: "bajo-costo" },
    ],
  },
  {
    id: "mora",
    titulo: "Mora creciente",
    icono: Wallet,
    resumen: "Una factura vencida puede cambiar cómo se confirma o despacha el siguiente pedido del cliente.",
    causa: "Un cliente demora el pago. Desde el día 31, la mora impide confirmar nuevos pedidos a crédito. Al llegar al día 61 puede aplicarse un bloqueo de despacho.",
    pista: "En Cartera, sigue el vencimiento, los cambios de tramo y la verificación del pago. En Despacho, revisa si hubo una salida pendiente por bloqueo.",
    ejemplo: "Un cliente prepara un pedido a crédito cuando su factura lleva 30 días vencida. Intenta confirmarlo al día siguiente y ya aplica la condición de contado. Si el cliente dice que pagó, Cartera debe verificar el pago antes de que se pueda reevaluar el saldo.",
    normal: ["Se emite la factura", "El cliente paga a tiempo", "Cartera verifica el pago", "Se evalúa el cupo al siguiente pedido"],
    problema: ["Vence la factura", "Se acumulan días de mora", "El cliente hace otro pedido", "Se comprueba su condición financiera"],
    decision: "¿Qué permite la condición vigente?",
    rutas: [
      { titulo: "De 31 a 60 días vencidos", texto: "Un nuevo pedido a crédito queda pendiente. Si el cliente acepta contado, se verifica el pago antes de despachar. La condición puede afectar su decisión de volver a comprar.", caso: "fuga" },
      { titulo: "Desde el día 61", texto: "El bloqueo puede frenar el despacho de un pedido ya confirmado. Tras verificar el pago, Dirección Financiera levanta el bloqueo si se resolvió la mora que lo motivó." },
    ],
  },
  {
    id: "stock",
    titulo: "Quiebre de stock",
    icono: Boxes,
    resumen: "La reposición llega incompleta y el pedido corre el riesgo de perder su fecha de entrega.",
    causa: "Baja el inventario y el proveedor entrega solo parte de la reposición. Si las unidades disponibles en esa bodega no alcanzan, el pedido sigue pendiente y puede vencer.",
    pista: "En Bodega, cruza las unidades recibidas y pendientes con los pedidos que esperan stock. En Despacho, compara la ventana solicitada con la entrega real.",
    ejemplo: "El cliente pide 20 unidades. Hay 12 disponibles en la bodega que despacha y 8 en otra. Si el traslado de esas 8 llega después del cierre de la ruta, se necesita otra forma de abastecer el pedido o acordar una fecha nueva.",
    normal: ["Compras pide reposición", "Bodega recibe las unidades", "Se confirma y asigna el pedido", "Logística despacha y entrega"],
    problema: ["Se retrasa la reposición", "Bodega recibe solo una parte", "El pedido espera unidades", "Se acerca el límite de entrega"],
    decision: "¿Alcanzan las unidades y el tiempo?",
    rutas: [
      { titulo: "Hay saldo y tiempo para la entrega", texto: "Se vuelve a comprobar el disponible y se confirma el pedido si también cumple las condiciones de pago.", caso: "mora" },
      { titulo: "Falta saldo o se pierde la ventana", texto: "El pedido puede vencer o entregarse tarde. En el recorrido guiado, Compras busca otro proveedor, Gerencia decide sobre el sobrecosto y Logística valida otra ruta. Una demora puede dar pistas si el cliente deja de comprar.", caso: "fuga" },
    ],
  },
  {
    id: "descuentos",
    titulo: "Descuentos fuera de política",
    icono: Tag,
    resumen: "Una oferta sale sin el control requerido y el descuento puede terminar aplicado en la factura.",
    causa: "Un canal externo envía una cotización con un descuento por encima del máximo permitido y sin autorización. Si el cliente la acepta y el pedido avanza, el exceso puede llegar a la factura.",
    pista: "En Comercial, busca «Cotización fuera de revisión» y comprueba el descuento, la autorización y la aceptación. Luego busca la factura vinculada en Cartera.",
    ejemplo: "Para un cliente minorista, un 11 % de descuento requiere revisión y un 14 % supera el tope especial del 13 %. Si el 14 % se envía por un canal externo, el envío queda registrado incluso si el cliente deja vencer la cotización.",
    normal: ["Comercial prepara el precio", "Supervisión revisa si corresponde", "Se envía una oferta válida", "El cliente decide si acepta"],
    problema: ["El descuento supera el máximo", "El canal externo envía sin autorización", "El cliente recibe la oferta", "Acepta dentro del plazo o la oferta vence"],
    decision: "¿La oferta llegó a facturarse?",
    rutas: [
      { titulo: "Queda en cotización o pedido pendiente", texto: "El exceso queda registrado desde el envío. Puede vencer sin facturarse o quedar pendiente por falta de stock o por la condición de pago.", caso: "stock" },
      { titulo: "El pedido avanza y se factura", texto: "El descuento reduce el importe neto. Si coincide con un costo al alza, puede reducir aún más el margen o dejar una pérdida.", caso: "margen" },
    ],
  },
  {
    id: "bajo-costo",
    titulo: "Venta bajo costo",
    icono: ReceiptText,
    resumen: "El importe facturado después del descuento queda por debajo de lo que costaron las unidades vendidas.",
    causa: "Un precio desactualizado del canal web puede quedar por debajo del costo del producto. Si se factura, el importe neto de la venta no cubre el costo de las unidades vendidas.",
    pista: "En Cartera, busca «Venta bajo costo». Cruza el precio ofrecido en Comercial, el descuento aplicado y el costo registrado en la factura.",
    ejemplo: "La web ofrece a 90.000 COP un producto cuya lista vigente es de 105.000 COP. Si el costo al facturar es de 95.000 COP, la venta pierde 5.000 COP por unidad incluso antes de aplicar un descuento.",
    normal: ["El canal muestra el precio vigente", "El cliente acepta la oferta", "Se confirma y factura el pedido", "El importe neto cubre el costo"],
    problema: ["La web ofrece un precio desactualizado", "El cliente acepta y el pedido avanza", "Se factura con el costo de ese momento", "El importe neto es menor al costo"],
    decision: "¿Qué explica la pérdida?",
    rutas: [
      { titulo: "Diferencia entre web y lista", texto: "Compara la cotización y la lista vigente para ubicar el precio desactualizado del canal." },
      { titulo: "Cambió el costo o hubo un descuento alto", texto: "Revisa ambos hechos si coinciden con la factura. Un costo al alza y un descuento pueden contribuir a la misma pérdida.", caso: "margen" },
    ],
  },
];

const TITULOS = Object.fromEntries(CASOS.map(({ id, titulo }) => [id, titulo]));

function EnlaceCaso({ caso, navegar }) {
  return <a className="guia-enlace-caso" href={rutaCaso(caso)} onClick={navegar}>
    {TITULOS[caso]} <ArrowRight size={14} aria-hidden="true" />
  </a>;
}

function Recorrido({ titulo, Icono, variante, pasos }) {
  return <div className={`recorrido recorrido-${variante}`}>
    <h3><Icono size={17} aria-hidden="true" />{titulo}</h3>
    <ol role="list">
      {pasos.map((paso, indice) => <li key={paso}>
        <span>{paso}</span>
        {indice < pasos.length - 1 && <ArrowRight size={17} aria-hidden="true" className="recorrido-flecha" />}
      </li>)}
    </ol>
  </div>;
}

function Ramas({ pregunta, rutas, navegar }) {
  return <div className="ramas">
    <h3 className="ramas-decision"><GitBranch size={17} aria-hidden="true" />{pregunta}</h3>
    <ul className="ramas-resultados" role="list">
      {rutas.map(({ titulo, texto, caso }) => <li key={titulo}>
        <h4>{titulo}</h4>
        <p>{texto}</p>
        {caso && <EnlaceCaso caso={caso} navegar={navegar} />}
      </li>)}
    </ul>
  </div>;
}

function Catalogo({ tituloRef, navegar }) {
  return <>
    <header className="guia-cabecera">
      <p className="empresa">Distribuidora Andina</p>
      <h1 id="titulo-escenarios" ref={tituloRef} tabIndex={-1}>Escenarios de la operación</h1>
      <p>Elige un escenario para comparar el flujo normal con el problema, ver cómo se conecta con otros casos y saber qué buscar en Planta.</p>
    </header>

    <ul className="guia-catalogo" role="list">
      {CASOS.map(({ id, titulo, resumen, icono: Icono }) => <li key={id}>
        <a className="panel guia-tarjeta" href={rutaCaso(id)} onClick={navegar}
          aria-labelledby={`tarjeta-titulo-${id}`} aria-describedby={`tarjeta-resumen-${id}`}>
          <span className="guia-icono"><Icono size={22} strokeWidth={1.7} aria-hidden="true" /></span>
          <h2 id={`tarjeta-titulo-${id}`}>{titulo}</h2>
          <p id={`tarjeta-resumen-${id}`}>{resumen}</p>
          <span className="guia-accion">Ver escenario <ArrowRight size={16} aria-hidden="true" /></span>
        </a>
      </li>)}
    </ul>

    <section className="panel guia-perfiles" aria-labelledby="titulo-perfiles">
      <div>
        <h2 id="titulo-perfiles">Perfiles de corrida</h2>
        <p>Elige el perfil en <strong>Nueva corrida</strong>.</p>
      </div>
      <dl>
        <div><dt>Semana habitual</dt><dd>Los pedidos llegan al ritmo ordinario, con las variaciones y demoras propias de la operación.</dd></div>
        <div><dt>Semana de campaña</dt><dd>Durante la campaña llegan más pedidos, algunos con más unidades, y los traslados pueden demorar más.</dd></div>
      </dl>
      <p className="guia-configuracion">Desactiva <strong>Incidentes operativos</strong> para comparar con las variaciones normales de cada perfil. Si los activas, los casos pueden coincidir o seguir abiertos al terminar la corrida.</p>
    </section>
  </>;
}

function Momentos({ momentos, cargando, fallo, verMomento, abrirDetalle }) {
  return <section className="panel guia-momentos" aria-labelledby="guia-titulo-momentos">
    <h2 id="guia-titulo-momentos">Momentos de la corrida</h2>
    {momentos.length > 0 ? <ol className="guia-momentos-lista">
      {momentos.map((momento, indice) => {
        const titulo = `titulo-momento-${indice}`;
        const fecha = `fecha-momento-${indice}`;
        return <li key={momento.id}>
          <time id={fecha} dateTime={new Date(momento.tiempo).toISOString()}><span>{dia(momento.tiempo)}</span><strong>{hora(momento.tiempo)}</strong></time>
          <div className="guia-momento-texto"><h3 id={titulo}>{momento.titulo}</h3><p>{momento.descripcion}</p></div>
          <div className="guia-momento-acciones">
            {momento.evento && <button type="button" className="boton guia-evidencia"
              aria-describedby={`${titulo} ${fecha}`} onClick={() => abrirDetalle(momento.evento)}>Evidencia</button>}
            <button type="button" className="boton secundario" aria-describedby={`${titulo} ${fecha}`}
              onClick={() => verMomento(momento)}><Crosshair size={15} aria-hidden="true" /> Ver en planta</button>
          </div>
        </li>;
      })}
    </ol> : <p>{cargando ? "Cargando los hechos de la corrida…" : fallo ? "No hay una corrida disponible para consultar." : "En este período no se encontró evidencia suficiente para este escenario."}</p>}
  </section>;
}

function DetalleCaso({ caso, tituloRef, navegar, reproduccion }) {
  const { titulo, icono: Icono, causa, normal, problema, decision, rutas, seguimiento, pista, ejemplo } = caso;
  return <article className="guia-detalle" aria-labelledby="titulo-escenarios">
    <header className="guia-cabecera">
      <a className="guia-volver" href={RUTA_ESCENARIOS} onClick={navegar}>
        <ArrowLeft size={16} aria-hidden="true" /> Todos los escenarios
      </a>
      <div className="guia-titulo-detalle">
        <span className="guia-icono"><Icono size={25} strokeWidth={1.7} aria-hidden="true" /></span>
        <h1 id="titulo-escenarios" ref={tituloRef} tabIndex={-1}>{titulo}</h1>
      </div>
      <p>{causa}</p>
      <a className="boton secundario guia-ir-agentes" href={rutaAgentes(caso.id)} onClick={navegar}>
        Investigar con Centinel
      </a>
    </header>

    <Momentos {...reproduccion} />

    <section className="panel guia-diagramas" aria-labelledby="guia-titulo-recorrido">
      <h2 id="guia-titulo-recorrido">Recorrido del caso</h2>
      <div className="guia-comparacion">
        <Recorrido titulo="Flujo normal" Icono={CheckCircle2} variante="normal" pasos={normal} />
        <Recorrido titulo="Con problema" Icono={TriangleAlert} variante="problema" pasos={problema} />
      </div>
      <Ramas pregunta={decision} rutas={rutas} navegar={navegar} />
      {seguimiento && <div className="guia-seguimiento">
        <Recorrido titulo={seguimiento.titulo} Icono={Route} variante="seguimiento" pasos={seguimiento.pasos} />
        <p>{seguimiento.nota}</p>
        <div className="guia-enlaces">{seguimiento.casos.map((caso) => <EnlaceCaso key={caso} caso={caso} navegar={navegar} />)}</div>
      </div>}
    </section>

    <div className="guia-contexto">
      <section className="panel" aria-labelledby="guia-titulo-ejemplo">
        <h2 id="guia-titulo-ejemplo">Ejemplo</h2>
        <p>{ejemplo}</p>
      </section>
      <section className="panel" aria-labelledby="guia-titulo-pista">
        <h2 id="guia-titulo-pista">Qué observar en Planta</h2>
        <p>{pista}</p>
      </section>
    </div>
  </article>;
}

export function Escenarios({ casoActivo, navegar, momentos, cargando, fallo, verMomento, abrirDetalle }) {
  const caso = CASOS.find(({ id }) => id === casoActivo);
  const tituloRef = useRef(null);

  useEffect(() => {
    tituloRef.current.focus({ preventScroll: true });
  }, [caso]);

  return <main id="contenido-escenarios" className="guia-escenarios" aria-labelledby="titulo-escenarios" tabIndex={-1}>
    {caso ? <DetalleCaso caso={caso} tituloRef={tituloRef} navegar={navegar}
      reproduccion={{ momentos: momentos[caso.id] ?? [], cargando, fallo, verMomento, abrirDetalle }} />
      : <Catalogo tituloRef={tituloRef} navegar={navegar} />}
  </main>;
}
