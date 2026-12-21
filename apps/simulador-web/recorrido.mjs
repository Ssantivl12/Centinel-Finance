import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright-core";

const baseURL = process.env.SIMULADOR_URL || "http://127.0.0.1:8010";
const browser = await chromium.launch(process.env.CHROME_BIN
  ? { executablePath: process.env.CHROME_BIN } : { channel: "chrome" });
try {
  const page = await browser.newPage({ baseURL, viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" });
  const errores = [];
  page.on("pageerror", error => errores.push(error.message));
  const porTexto = text => page.getByText(text, { exact: true });
  const comprobarAncho = async () => assert.ok(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), page.url());
  const nav = vista => page.locator(".barra-vistas").getByText(vista, { exact: true }).click();

  const externos = new Set();
  page.on("request", req => {
    const url = new URL(req.url());
    if (url.protocol.startsWith("http") && url.origin !== new URL(baseURL).origin) externos.add(url.origin);
  });
  await page.goto("/");
  await page.locator(".barra-arquitectura").focus();
  await page.keyboard.press("Enter");
  await page.getByRole("heading", { name: "Cómo funciona Centinel" }).waitFor();
  await page.locator("#contenido-evaluacion:focus").waitFor();
  const selector = page.locator(".tec-ejemplo select");
  assert.equal(await selector.inputValue(), "stock");
  assert.equal(await page.locator(".tec-ejemplo li").count(), 4);
  assert.equal(await selector.locator("option").count(), 6);
  for (const id of ["fuga", "mora", "descuentos", "stock", "bajo-costo", "margen"]) {
    await selector.selectOption(id);
    assert.equal(new URL(page.url()).searchParams.get("flujo"), id);
    assert.equal(await page.locator(".tec-ejemplo .primario").getAttribute("href"), "/?vista=escenarios#caso-" + id);
  }
  await page.reload();
  assert.equal(await selector.inputValue(), "margen");
  await page.locator(".tec-ejemplo .primario").click();
  await page.getByRole("heading", { level: 1, name: "Erosión del margen" }).waitFor();
  await page.goBack();
  assert.equal(await selector.inputValue(), "margen");
  await porTexto("Probar el caso guiado").filter({ visible: true }).click();
  await page.locator(".lab-opciones").waitFor();
  await nav("Caso guiado");
  await page.locator(".lab-opciones button").nth(1).focus();
  await page.keyboard.press("Enter");
  await porTexto("Aprobar $30.000").click();
  await porTexto("Ofrecer 5 % de contado").click();
  await page.locator(".lab-balance[data-cumple=true]").waitFor();
  assert.match(await page.locator(".lab-pregunta").innerText(), /Entrega a tiempo/);
  if (process.env.CAPTURAS) {
    await page.screenshot({ path: process.env.CAPTURAS + "/decisiones.png", fullPage: true });
  }
  await page.locator(".lab-contraste select").selectOption({ index: 1 });
  assert.match(await page.locator(".lab-alternativa").innerText(), /reprogramada/);
  await page.locator(".lab-expediente ol button").last().click();
  await porTexto("Solicitar el 11 %").click();
  await page.locator(".lab-balance[data-cumple=false]").waitFor();
  await page.getByRole("radio", { name: "Adversas" }).check();
  await page.getByRole("heading", { name: "Sin acuerdo de entrega" }).waitFor();
  const descarga = page.waitForEvent("download");
  await porTexto("Descargar registro").click();
  const registro = JSON.parse(await readFile(await (await descarga).path(), "utf8"));
  assert.equal(registro.resultado.indicadores[0].valor, -30000);
  assert.deepEqual(registro.efectos, []);

  for (const flujo of ["fuga", "mora", "stock", "descuentos", "margen", "bajo-costo"]) {
    await nav("Escenarios");
    await page.locator(`.guia-tarjeta[href$="caso-${flujo}"]`).click();
    const titulo = await page.locator(".caso-cabecera h1").innerText();
    assert.equal(await page.locator(".guia-escenarios select:visible").count(), 0);
    await porTexto("Investigar caso").click();
    await page.locator(".agente-respuesta").waitFor();
    await page.locator(".lab-supuesto").waitFor();
    assert.equal(await page.locator(".guia-diagramas").isVisible(), true);
    assert.equal(await page.locator(".caso-cabecera h1").innerText(), titulo);
    assert.equal(await page.locator(".barra-vistas [aria-current]").innerText(), "Escenarios");
    await page.locator(".lab-opciones button").last().click();
    await page.locator(".lab-contraste").waitFor();
    assert.equal(await page.locator(".lab-comparacion").count(), 3);
    await page.getByRole("link", { name: "Comparar en planta" }).click();
    await page.locator(".cmp-ramas").waitFor();
    assert.equal(await page.locator(".rama").count(), 2);
    await page.locator(".cmp-analisis summary").click();
    assert.match(await page.locator(".cmp-analisis").innerText(), /Hecho de origen/);
    assert.equal(await page.locator(".cmp-selectores select:visible").count(), 0);
    assert.match(await page.locator(".cmp-origen").innerText(), new RegExp(titulo));
    assert.equal(await page.locator(".cmp-selectores select").nth(1).inputValue(), flujo);
    await porTexto("Final").click();
    await porTexto("Decisión").click();
    await page.goBack();
    await page.locator(".lab-contraste").waitFor();
    await comprobarAncho();
  }
  await nav("Evaluación");
  await page.locator(".lab-pruebas").waitFor();

  await page.locator(".lab-titulo select").selectOption("fuga");
  await page.locator(".lab-auditoria summary").click();
  await page.locator(".lab-auditoria select").selectOption("18");
  assert.match(await page.locator(".lab-auditoria").innerText(), /Alerta sin incidente/);
  await page.locator(".lab-medicion details").nth(1).locator("summary").click();
  assert.match(await page.locator(".lab-aciertos").last().innerText(), /de/);
  const enlaceSemana = page.locator(".lab-auditoria a").first();
  const semana = new URL(await enlaceSemana.getAttribute("href"), baseURL);
  assert.equal(semana.searchParams.get("incidentes"), "0");
  await enlaceSemana.click();
  await page.locator(".lab-opciones button").last().click();
  await page.locator(".cmp-ramas").waitFor();
  assert.equal(await page.locator(".cmp-selectores select").nth(2).inputValue(), semana.searchParams.get("id"));
  await porTexto("Final").click();
  await nav("Evaluación");
  await porTexto("Ver validación de 48 semanas").click();
  await page.locator(".por-flujo").waitFor();
  assert.equal(await page.locator("button.fila-flujo").count(), 6);
  await page.locator("button.fila-flujo").first().click();
  assert.equal(await page.locator(".lab-titulo select").evaluate(s => document.activeElement === s), true);
  await porTexto("Tecnología").click();
  assert.equal(await page.locator(".tecnologia article").count(), 7);
  await porTexto("Mis decisiones (9)").click();
  assert.equal(await page.locator(".lab-fila").count(), 9);
  await page.locator(".lab-fila").first().click();
  await porTexto("Probar otra ruta").click();

  for (const width of [930, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 830 });
    await page.locator(".lab-opciones").waitFor();
    await comprobarAncho();
  }
  await porTexto("Todos los escenarios").click();
  await page.locator('.guia-tarjeta[href$="caso-descuentos"]').click();
  await porTexto("Investigar caso").click();
  await porTexto("Retirar y esperar").click();
  await page.locator(".lab-contraste").waitFor();
  await comprobarAncho();
  await nav("Evaluación");
  await page.locator(".lab-pruebas").waitFor();
  await comprobarAncho();
  await porTexto("Tecnología").click();
  await comprobarAncho();
  assert.equal(await page.locator(".tec-capas dt").count(), 3);
  await page.locator(".tec-arquitectura summary").click();
  await comprobarAncho();
  await page.getByRole("link", { name: /Revisar una oferta/ }).click();
  await page.locator(".lab-opciones").waitFor();
  const lista = page.locator(".agente-lista button");
  const cambiarHecho = () => porTexto("Cambiar hecho").click();
  const filtrar = nombre => page.locator(".agente-filtros").getByText(nombre).click();
  await cambiarHecho();
  await filtrar("Con decisión");
  assert.ok(await lista.count() > 12);
  const original = await page.locator(".agente-seleccion h3").innerText();
  await filtrar("Solo revisión");
  assert.equal(await page.locator(".agente-seleccion h3").innerText(), original);
  await lista.first().click();
  await porTexto("Investigar caso").click();
  await page.locator(".agente-aviso").waitFor();
  assert.equal(await page.locator(".lab-opciones").count(), 0);
  await cambiarHecho();
  await filtrar("Priorizados");
  await lista.first().click();
  await page.locator(".agente-prioridad").waitFor();
  await comprobarAncho();

  await page.setViewportSize({ width: 1280, height: 900 });
  await nav("Escenarios");
  await page.locator('.guia-tarjeta[href$="caso-fuga"]').click();
  await porTexto("Cómo lo analiza Centinel").click();
  assert.equal(await selector.inputValue(), "fuga");
  await page.goBack();
  await porTexto("Ver el hecho seleccionado").click();
  assert.equal(await page.evaluate(() => document.activeElement.id), "contenido-agentes");
  await cambiarHecho();
  await lista.nth(1).focus();
  await page.keyboard.press("Enter");
  const hecho = new URL(page.url()).searchParams.get("id");
  assert.ok(hecho);
  const seleccion = await page.locator(".agente-seleccion p").innerText();
  await porTexto("Investigar caso").click();
  await page.locator(".lab-opciones").waitFor();
  const enlace = new URL(page.url());
  assert.equal(enlace.searchParams.get("flujo"), "fuga");
  assert.equal(enlace.searchParams.get("id"), hecho);
  assert.ok(enlace.searchParams.get("revision"));
  await page.locator(".agente-resultado:focus").waitFor();
  await page.locator(".agente-demostracion > summary").click();
  await porTexto("Comparar con revisión fija").click();
  await page.locator(".agente-comparacion").waitFor();
  await page.goBack();
  await porTexto("Investigar caso").waitFor();
  assert.equal(await page.locator(".agente-seleccion p").innerText(), seleccion);
  await page.goto(enlace.href);
  await page.locator(".lab-opciones").waitFor();
  assert.equal(await page.locator(".agente-seleccion p").innerText(), seleccion);
  assert.ok((await page.locator(".lab-controles").innerText()).includes(seleccion.split(" · ")[0]));
  await page.route("**/api/agentes/decision?*", route => route.abort(), { times: 1 });
  await page.locator(".lab-opciones button").last().click();
  await porTexto("Reintentar").click();
  await page.locator(".lab-contraste").waitFor();
  await page.goto("/?vista=decisiones&flujo=fuga&revision=antigua&id=obsoleto");
  await porTexto("El caso pertenece a otra corrida").waitFor();
  await porTexto("Ver casos actuales").click();
  await page.locator(".lab-opciones").waitFor();
  for (const ejemplo of ["campana", "presion"]) {
    await page.goto("/?vista=comparar&ejemplo=" + ejemplo + "&flujo=fuga");
    for (const flujo of ["fuga", "mora", "stock", "descuentos", "margen", "bajo-costo"]) {
      await porTexto("Cambiar origen").click();
      const filtros = page.locator(".cmp-selectores select");
      await filtros.nth(1).selectOption(flujo);
      await page.locator(".cmp-regla").waitFor();
      assert.equal(await page.locator(".lab-supuesto").count(), 0);
      await page.locator(".lab-opciones button").nth(1).click();
      await page.locator(".cmp-ramas").waitFor();
      const reloj = page.getByRole("slider", { name: "Tiempo de ambas plantas" });
      const corte = Number(await reloj.inputValue());
      await porTexto("Siguiente hito").click();
      assert.ok(Number(await reloj.inputValue()) > corte);
      if (ejemplo === "campana" && flujo === "stock") {
        const indicadores = page.locator(".rama-cifras strong");
        assert.deepEqual(await indicadores.allTextContents(), ["91 uds. pendientes", "0 uds. pendientes"]);
        if (process.env.CAPTURAS) {
          await page.locator(".rama-planta canvas").last().waitFor();
          await page.screenshot({ path: process.env.CAPTURAS + "/comparacion-planta.png", fullPage: true });
        }
        await page.getByRole("radio", { name: "Adversas" }).check();
        await porTexto("Siguiente hito").click();
        assert.deepEqual(await indicadores.allTextContents(), ["91 uds. pendientes", "46 uds. pendientes"]);
        await page.setViewportSize({ width: 320, height: 830 });
        await comprobarAncho();
        await page.setViewportSize({ width: 1280, height: 900 });
        await reloj.focus();
        await page.keyboard.press("Home");
        assert.deepEqual(await indicadores.allTextContents(), ["Sin señal todavía", "Sin señal todavía"]);
      }
      await porTexto("Final").click();
      assert.equal(await page.locator(".rama li").count() > 2, true);
      await porTexto("Decisión").click();
      assert.equal(Number(await reloj.inputValue()), corte);
      await comprobarAncho();
    }
  }
  await porTexto("Cambiar decisión").click();
  await page.route("**/api/agentes/comparacion?*", route => route.abort(), { times: 1 });
  await page.locator(".lab-opciones button").last().click();
  await porTexto("Reintentar").click();
  await page.locator(".cmp-ramas").waitFor();
  assert.deepEqual([...externos], [], "La demo solo debe consultar recursos locales");
  assert.deepEqual(errores, []);
  console.log("OK · Arquitectura, seis escenarios, recursos locales, guion, 18 recorridos de planta, evaluación, descarga, teclado, reintento y cambio de revisión.");
} finally {
  await browser.close();
}
