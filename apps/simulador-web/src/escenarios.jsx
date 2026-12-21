import React from "react";
import {
  ArrowLeft, ArrowRight, Store, Boxes, CheckCircle2, Crosshair, GitBranch, ReceiptText, Route, Tag,
  TrendingDown, TriangleAlert, UserRoundMinus, Wallet,
} from "lucide-react";
import { dia, hora } from "./reproduccion.js";
import "./escenarios.css";

export const RUTA_ESCENARIOS = "/?vista=escenarios";
export const rutaCaso = (id, params = {}) => {
  const consulta = new URLSearchParams({ vista: "escenarios", ...params });
  return `/?${consulta}#caso-${id}`;
};

export const rutaArquitectura = (flujo) => {
  const params = new URLSearchParams({ vista: "evaluacion", seccion: "tecnologia" });
  if (Object.hasOwn(TITULOS, flujo)) params.set("flujo", flujo);
  return "/?" + params;
};

export const CASOS = [
  {
    id: "fuga",
    titulo: "Fuga de clientes",
    icono: UserRoundMinus,
    resumen: "Un cliente habitual deja de hacer pedidos.",
    analisis: "Centinel consulta la deuda y, si hace falta, el inventario. El motivo de la pausa queda abierto.",
    accion: "Comercial elige entre esperar o contactar al cliente.",
    resultado: "¿Se confirmó una necesidad en siete días?",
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
    resumen: "Sube el costo de un producto y el precio sigue igual.",
    analisis: "Centinel calcula cuánto queda de la venta después de cubrir el costo.",
    accion: "Comercial y Gerencia prueban otro precio o mantienen el actual.",
    resultado: "¿La próxima venta alcanza un margen del 20 %?",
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
    titulo: "Mora y cartera",
    icono: Wallet,
    resumen: "Vence una factura y queda saldo por cobrar.",
    analisis: "Centinel revisa el saldo y distingue un aviso de pago de un abono verificado.",
    accion: "Cartera elige entre verificar el pago ahora o al cierre.",
    resultado: "¿Se verificó el abono en las primeras ocho horas?",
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
    resumen: "El proveedor entrega solo parte del pedido.",
    analisis: "Centinel identifica qué producto falta, en qué bodega y cuántas unidades quedan por recibir.",
    accion: "Compras puede esperar o pedir a Gerencia que autorice un envío urgente.",
    resultado: "¿Llegaron las unidades en 24 horas? ¿Cuánto costó el envío?",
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
    resumen: "El cliente recibe una oferta con un descuento excesivo.",
    analisis: "Centinel compara el descuento con los límites del segmento del cliente.",
    accion: "Supervisión Comercial decide si retira, corrige o revisa la oferta.",
    resultado: "¿El cliente aceptó una oferta dentro de los límites?",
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
    resumen: "Una venta facturada deja una pérdida.",
    analisis: "Centinel contrasta el importe después del descuento con el costo de las unidades.",
    accion: "Gerencia decide cuándo revisar la pérdida. La factura se conserva.",
    resultado: "¿Se registró la revisión en las primeras dos horas?",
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

export const TITULOS = Object.fromEntries(CASOS.map(({ id, titulo }) => [id, titulo]));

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

function Ramas({ pregunta, rutas }) {
  return <div className="ramas">
    <h3 className="ramas-decision"><GitBranch size={17} aria-hidden="true" />{pregunta}</h3>
    <ul className="ramas-resultados" role="list">
      {rutas.map(({ titulo, texto }) => <li key={titulo}>
        <h4>{titulo}</h4>
        <p>{texto}</p>
      </li>)}
    </ul>
  </div>;
}

export const rutaAgentes = (flujo, params = {}) => "/?" + new URLSearchParams({ vista: "agentes", flujo, ...params });
export const rutaDecision = (flujo, params = {}) => "/?" + new URLSearchParams({ vista: "decisiones", flujo, ...params });

function Catalogo({ navegar }) {
  return <>
    <header className="guia-cabecera">
      <p className="empresa">Distribuidora Andina · Datos sintéticos</p>
      <h1>Escenarios</h1>
      <p>Elige un problema, revisa los hechos y compara dos formas de actuar.</p>
    </header>
    <a className="guia-inicio" href={rutaDecision("guia")} onClick={navegar}>
      <Store size={30} aria-hidden="true" />
      <div><strong>Caso guiado · Ferretería Norte</strong>
        <p>Un cliente habitual lleva 22 días sin comprar. Decide cómo contactarlo y qué puedes prometerle.</p></div>
      <span>Empezar <ArrowRight size={17} aria-hidden="true" /></span>
    </a>
    <h2 className="guia-subtitulo">Problemas de la operación</h2>
    <ul className="guia-catalogo" role="list">
      {CASOS.map(({ id, titulo, resumen, accion, icono: Icono }) => <li key={id}>
        <a className="panel guia-tarjeta" href={rutaCaso(id)} onClick={navegar}
          aria-labelledby={`tarjeta-titulo-${id}`} aria-describedby={`tarjeta-resumen-${id}`}>
          <span className="guia-icono"><Icono size={21} strokeWidth={1.7} aria-hidden="true" /></span>
          <h3 id={`tarjeta-titulo-${id}`}>{titulo}</h3>
          <p id={`tarjeta-resumen-${id}`}>{resumen} {accion}</p>
          <ArrowRight className="guia-accion" size={17} aria-hidden="true" />
        </a>
      </li>)}
    </ul>
  </>;
}

function Momentos({ momentos, cargando, fallo, verMomento, abrirDetalle }) {
  return <section className="panel guia-momentos" aria-labelledby="guia-titulo-momentos">
    <h2 id="guia-titulo-momentos">Otros momentos de la corrida</h2>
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

export function Escenarios({ navegar }) {
  return <main id="contenido-escenarios" className="guia-escenarios" tabIndex={-1}>
    <Catalogo navegar={navegar} />
  </main>;
}

export function Escenario({ flujo, navegar, momentos, cargando, fallo, verMomento, abrirDetalle, children }) {
  const caso = CASOS.find(c => c.id === flujo);
  const { icono: Icono, causa, normal, problema, decision, rutas, seguimiento, pista, ejemplo } = caso;
  const relacionados = new Set([...rutas.map(r => r.caso).filter(Boolean), ...(seguimiento?.casos || [])]);
  return <main id="contenido-escenarios" className="guia-escenarios" tabIndex={-1}>
    <header className="caso-cabecera">
      <a className="guia-volver" href={RUTA_ESCENARIOS} onClick={navegar}>
        <ArrowLeft size={16} aria-hidden="true" /> Todos los escenarios
      </a>
      <div className="guia-titulo-detalle">
        <span className="guia-icono"><Icono size={23} aria-hidden="true" /></span>
        <h1>{caso.titulo}</h1>
      </div>
      <p className="caso-intro">{causa}</p>
      <div className="guia-accesos">
        <button type="button" className="boton primario" onClick={() => {
          const destino = document.getElementById("contenido-agentes");
          destino.focus({ preventScroll: true });
          destino.scrollIntoView();
        }}>Ver el hecho seleccionado <ArrowRight size={15} aria-hidden="true" /></button>
        <a className="guia-enlace-caso" href={rutaArquitectura(flujo)} onClick={navegar}>Cómo lo analiza Centinel</a>
      </div>
    </header>
    <section className="panel guia-diagramas" aria-labelledby="guia-titulo-recorrido">
      <h2 id="guia-titulo-recorrido">Cómo cambia la operación</h2>
      <div className="guia-comparacion">
        <Recorrido titulo="Flujo normal" Icono={CheckCircle2} variante="normal" pasos={normal} />
        <Recorrido titulo="Con problema" Icono={TriangleAlert} variante="problema" pasos={problema} />
      </div>
      <Ramas pregunta={decision} rutas={rutas} />
      {seguimiento && <div className="guia-seguimiento">
        <Recorrido titulo={seguimiento.titulo} Icono={Route} variante="seguimiento" pasos={seguimiento.pasos} />
        <p>{seguimiento.nota}</p>
      </div>}
    </section>
    {children}
    <aside className="guia-referencias" aria-label="Material de consulta">
      <div className="guia-contexto">
        <section>
          <h2>Ejemplo ilustrativo</h2>
          <p>{ejemplo}</p>
        </section>
        <section>
          <h2>Qué observar en Planta</h2>
          <p>{pista}</p>
        </section>
      </div>
      <Momentos momentos={momentos[flujo] ?? []} cargando={cargando} fallo={fallo}
        verMomento={verMomento} abrirDetalle={abrirDetalle} />
      <h2>Para seguir explorando</h2>
      <div className="guia-enlaces">
        {[...relacionados].map(id => <EnlaceCaso key={id} caso={id} navegar={navegar} />)}
        {flujo === "fuga" && <a className="guia-enlace-caso" href={rutaDecision("guia")} onClick={navegar}>Caso guiado de Ferretería Norte</a>}
      </div>
    </aside>
  </main>;
}
