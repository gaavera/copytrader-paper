/**
 * Las pantallas, en un navegador de verdad y contra la API de verdad.
 *
 * No comprueban que «la página carga», que no dice nada. Comprueban las tres cosas que sí se
 * rompen sin que nadie se entere: que ninguna pantalla revienta al renderizar, que ninguna enseña
 * un hueco de datos disfrazado de valor, y que sin sesión no se ve nada.
 *
 * Hace falta la aplicación levantada; si no responde, los tests lo dicen y no fingen pasar.
 *
 *     npm run test:e2e
 */

import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { after, before, describe, it } from "node:test";
import type { Browser, ConsoleMessage, Page } from "playwright";

// Playwright y su Chromium vienen con la máquina, fuera del árbol de este proyecto: no es una
// dependencia que se instale aquí, y por eso no está en package.json. Node lo encuentra por la vía
// de CommonJS pero no por la de módulos, así que se carga con createRequire a propósito.
const { chromium } = createRequire(import.meta.url)("playwright") as typeof import("playwright");

const BASE = process.env.BIOSPHERE_E2E_URL ?? "http://localhost:3000";
const USER = process.env.BIOSPHERE_E2E_USER ?? "admin";
const PASSWORD = process.env.BIOSPHERE_E2E_PASSWORD ?? "admin-de-pruebas";

/** Las once pantallas de la aplicación. Si se añade una, se añade aquí. */
const SCREENS = [
  "/",
  "/monitorizacion",
  "/analitica",
  "/automatizacion",
  "/dispositivos",
  "/cultivos",
  "/gemelo",
  "/inteligencia",
  "/recursos",
  "/ajustes",
] as const;

/**
 * Lo que nunca debe aparecer en pantalla. Cada uno es un hueco de datos que se coló hasta el final
 * sin que nadie lo convirtiera en «—»: son exactamente los defectos que se corrigieron en el
 * formato, vistos desde el otro lado.
 */
const NEVER = ["undefined", "NaN", "Invalid Date", "[object Object]", "— %", "−—"];

let browser: Browser;

async function signedIn(): Promise<Page> {
  const page = await browser.newPage();
  await page.goto(`${BASE}/entrar`, { waitUntil: "domcontentloaded" });
  // Por la etiqueta y no por el selector: si un campo deja de ser alcanzable por su etiqueta, eso
  // es un problema de accesibilidad real y este test se entera.
  await page.getByLabel("Usuario").fill(USER);
  await page.getByLabel("Contraseña").fill(PASSWORD);
  await page.click('button[type="submit"]');
  await page.waitForURL((url) => !url.pathname.startsWith("/entrar"), { timeout: 15000 });
  return page;
}

before(async () => {
  const reachable = await fetch(`${BASE}/entrar`).then(
    (r) => r.ok,
    () => false,
  );
  assert.ok(reachable, `La aplicación no responde en ${BASE}. Levántala antes de estos tests.`);
  browser = await chromium.launch({ args: ["--no-sandbox"] });
});

after(async () => {
  await browser?.close();
});

describe("sesión", () => {
  it("sin sesión no se ve ninguna pantalla", async () => {
    const page = await browser.newPage();
    for (const screen of SCREENS) {
      await page.goto(`${BASE}${screen}`, { waitUntil: "networkidle" });
      assert.match(new URL(page.url()).pathname, /^\/entrar/, `${screen} se vio sin sesión`);
    }
    await page.close();
  });

  it("una contraseña equivocada lo dice, y no pasa", async () => {
    const page = await browser.newPage();
    await page.goto(`${BASE}/entrar`, { waitUntil: "domcontentloaded" });
    await page.getByLabel("Usuario").fill(USER);
    await page.getByLabel("Contraseña").fill("esta-no-es");
    await page.click('button[type="submit"]');
    await page.waitForTimeout(2000);
    assert.match(new URL(page.url()).pathname, /^\/entrar/);
    const text = await page.locator("body").innerText();
    assert.ok(/credencial|incorrect|no v[aá]lid/i.test(text), `Sin aviso visible. Se vio: ${text.slice(0, 200)}`);
    await page.close();
  });
});

describe("las pantallas", () => {
  for (const screen of SCREENS) {
    it(`${screen} se dibuja sin romperse y sin huecos disfrazados`, async () => {
      const page = await signedIn();
      const problems: string[] = [];
      page.on("console", (message: ConsoleMessage) => {
        if (message.type() === "error") problems.push(message.text());
      });
      page.on("pageerror", (error) => problems.push(`excepción: ${error.message}`));

      await page.goto(`${BASE}${screen}`, { waitUntil: "networkidle" });
      await page.waitForTimeout(1200); // margen para la primera carga de datos del sondeo

      assert.equal(new URL(page.url()).pathname, screen, "la pantalla redirigió a otro sitio");
      assert.deepEqual(problems, [], `errores en consola en ${screen}`);

      const text = await page.locator("body").innerText();
      assert.ok(text.trim().length > 40, `${screen} se quedó casi en blanco`);
      for (const forbidden of NEVER) {
        assert.ok(!text.includes(forbidden), `${screen} enseña «${forbidden}»:\n${text.slice(0, 400)}`);
      }
      await page.close();
    });
  }
});

describe("sondeo", () => {
  it("una respuesta lenta no pisa a la que se pidió después", async () => {
    /*
     * La condición de carrera que tenía `useResource`, reproducida con el hook de verdad.
     *
     * El estado del invernadero se vuelve a pedir cada cinco segundos. Si la primera petición tarda
     * más que ese intervalo, la segunda sale antes de que vuelva la primera, y el servidor las
     * contesta en el orden que quiera. Antes se aplicaba la última en llegar, así que una respuesta
     * vieja podía quedarse en pantalla por delante de una más nueva. Ahora cada petición lleva su
     * número de orden y solo se aplica si sigue siendo la última pedida.
     *
     * La primera respuesta dice «manual» y tarda siete segundos; las siguientes dicen «automático»
     * y contestan al instante. Lo que debe leerse al final es «automático».
     */
    const page = await signedIn();
    let served = 0;
    await page.route("**/api/v1/greenhouses/*/snapshot", async (route) => {
      served += 1;
      const mine = served;
      // De la tercera en adelante se quedan sin contestar. Sin esto el test no probaba nada: el
      // sondeo vuelve a pedir a los diez segundos y esa tercera respuesta corregía el estado justo
      // antes de mirar la pantalla, así que pasaba igual con la carrera dentro. Comprobado quitando
      // el arreglo: pasaba.
      if (mine >= 3) return;
      const response = await route.fetch();
      const body = (await response.json()) as { greenhouse: { control_mode: string } };
      body.greenhouse.control_mode = mine === 1 ? "manual" : "automatic";
      if (mine === 1) await new Promise((wake) => setTimeout(wake, 7000));
      await route.fulfill({ response, body: JSON.stringify(body) });
    });

    await page.goto(`${BASE}/monitorizacion`, { waitUntil: "domcontentloaded" });
    // La segunda sale en el segundo 5 y contesta al momento; la primera vuelve en el séptimo. Se
    // mira en el octavo: después de que la vieja haya llegado y antes de que nada más la tape.
    await page.waitForTimeout(8500);

    assert.ok(served >= 2, `El sondeo no llegó a solaparse: solo ${served} petición(es)`);
    const text = await page.locator("body").innerText();
    assert.ok(text.includes("Modo automático"), `no se ve la respuesta más nueva. Se lee: ${text.slice(-300)}`);
    assert.ok(!text.includes("Modo manual"), "la respuesta vieja pisó a la nueva");
    await page.close();
  });
});
