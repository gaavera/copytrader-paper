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

describe("límites de seguridad en pantalla", () => {
  it("se ven todos los motivos, no solo el primero", async () => {
    /*
     * El supervisor encadena límites, y el que manda suele ser el último. Con 45 °C y una racha de
     * 18 m/s apunta dos cosas: «ventilación forzada» y «viento superior a 15 m/s», y la ventana
     * acaba al 10 %. Enseñando solo el primero, el operador lee que la ventilación está forzada
     * mientras ve la ventana casi cerrada, y lo que explica la contradicción es justo el motivo que
     * no se ve.
     *
     * Los motivos se inyectan en la respuesta en vez de provocarlos en el simulador: lo que se
     * comprueba es que la interfaz no esconde lo que la API sí le da.
     */
    const page = await signedIn();
    const reasons = ["Ventilación forzada: 40 °C o más", "Viento superior a 15 m/s"];
    await page.route("**/api/v1/greenhouses/*/snapshot", async (route) => {
      const response = await route.fetch();
      const body = (await response.json()) as {
        actuators: { type: string; notes: string[]; level: number }[];
      };
      const window = body.actuators.find((each) => each.type === "window") ?? body.actuators[0];
      window.notes = reasons;
      window.level = 0.1;
      await route.fulfill({ response, body: JSON.stringify(body) });
    });

    await page.goto(`${BASE}/automatizacion`, { waitUntil: "networkidle" });
    await page.waitForTimeout(1500);
    const text = await page.locator("body").innerText();
    for (const reason of reasons) {
      assert.ok(text.includes(reason), `falta el motivo «${reason}» en la pantalla`);
    }
    await page.close();
  });
});

describe("formulario de ciclo", () => {
  it("una densidad fuera de rango no se puede ni enviar", async () => {
    /*
     * La API valida el rango y contesta 422, pero su mensaje viene en inglés y con el nombre interno
     * del campo, en una aplicación que está entera en español. Comprobarlo también en el cliente no
     * sustituye a la validación del servidor: la evita.
     */
    const page = await signedIn();
    await page.goto(`${BASE}/cultivos`, { waitUntil: "networkidle" });
    const density = page.getByLabel("Plantas por m²");
    if ((await density.count()) === 0) {
      // Hay un ciclo abierto: el formulario de siembra no se enseña. Se cierra para poder probarlo.
      const close = page.getByRole("button", { name: /Cerrar ciclo/i });
      assert.ok(await close.count(), "ni formulario de siembra ni ciclo que cerrar");
      await close.click();
      await page.waitForTimeout(1500);
    }
    const start = page.getByRole("button", { name: /Iniciar ciclo/i });
    await page.getByLabel("Plantas por m²").fill("0");
    await page.waitForTimeout(300);
    assert.equal(await start.isDisabled(), true, "con 0 plantas por m² el botón debe estar inerte");
    await page.getByLabel("Plantas por m²").fill("99");
    await page.waitForTimeout(300);
    assert.equal(await start.isDisabled(), true, "99 plantas por m² está fuera del rango que admite la API");
    await page.getByLabel("Plantas por m²").fill("2,5");
    await page.waitForTimeout(300);
    assert.equal(await start.isDisabled(), false, "2,5 es un valor válido y debería dejar sembrar");
    await page.close();
  });

  it("sembrar y cerrar un ciclo se ve en la pantalla", async () => {
    const page = await signedIn();
    await page.goto(`${BASE}/cultivos`, { waitUntil: "networkidle" });
    if ((await page.getByRole("button", { name: /Cerrar ciclo/i }).count()) === 0) {
      await page.getByLabel("Plantas por m²").fill("2,5");
      await page.getByRole("button", { name: /Iniciar ciclo/i }).click();
      await page.waitForTimeout(2000);
    }
    const text = await page.locator("body").innerText();
    assert.ok(/d[ií]a\s*\d|Cerrar ciclo/i.test(text), `no se ve ciclo activo. Se lee: ${text.slice(0, 300)}`);
    assert.ok(!text.includes("plants_per_m2"), "el nombre interno del campo no es para el usuario");
    await page.close();
  });
});

/** Cambia el modo de control usando la sesión de la página, que ya lleva la cookie. */
async function mode(page: Page, wanted: "manual" | "assisted" | "automatic"): Promise<number> {
  const id = await page.evaluate(async () => {
    const list = await fetch("/api/v1/greenhouses").then((r) => r.json());
    return list[0].id as number;
  });
  const status = await page.evaluate(
    async ([gid, m]) =>
      (
        await fetch(`/api/v1/greenhouses/${gid}/control/mode`, {
          method: "PUT",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ mode: m }),
        })
      ).status,
    [id, wanted] as [number, string],
  );
  assert.equal(status, 200, `no se pudo poner el modo ${wanted}`);
  return id;
}

describe("ordenar un equipo a mano", () => {
  it("pide confirmación, avisa del supervisor y deja la orden registrada", async () => {
    const page = await signedIn();
    try {
      const greenhouse = await mode(page, "manual");
      const counted = async () =>
        page.evaluate(async (gid) => {
          const rows = await fetch(`/api/v1/greenhouses/${gid}/commands?limit=50`).then((r) => r.json());
          return rows.filter((row: { origin: string }) => row.origin === "user").length;
        }, greenhouse);
      const before_ = await counted();
      await page.goto(`${BASE}/automatizacion`, { waitUntil: "networkidle" });

      const toggle = page.getByRole("button", { name: /^(Encender|Apagar)$/ }).first();
      const asked = (await toggle.innerText()).trim();
      await toggle.click();

      // El diálogo no es decoración: dice que la orden queda con el usuario y que el supervisor
      // puede modificarla. Un operador que no lee eso no sabe por qué su orden sale recortada.
      const dialog = page.getByRole("dialog");
      await dialog.waitFor({ state: "visible", timeout: 5_000 });
      const warning = await dialog.innerText();
      assert.match(warning, /supervisor de seguridad/, "el diálogo tiene que nombrar al supervisor");
      assert.match(warning, /registrada con tu usuario/);

      await dialog.getByRole("button", { name: "Confirmar" }).click();
      await dialog.waitFor({ state: "detached", timeout: 10_000 });

      // Y queda constancia de quién la ordenó. Mirar si pone «admin» en algún sitio no serviría:
      // la cabecera lleva el usuario de la sesión siempre, así que esa comprobación pasaría sin
      // haber ordenado nada. Se cuentan las órdenes del usuario antes y después.
      const mine = async () =>
        page.evaluate(async (gid) => {
          const rows = await fetch(`/api/v1/greenhouses/${gid}/commands?limit=50`).then((r) => r.json());
          return rows.filter((row: { origin: string }) => row.origin === "user").length;
        }, greenhouse);
      let now = before_;
      for (let wait = 0; wait < 10 && now === before_; wait += 1) {
        await page.waitForTimeout(1_000);
        now = await mine();
      }
      assert.equal(now, before_ + 1, `la orden de "${asked}" no quedó registrada como del usuario`);

      const body = await page.locator("body").innerText();
      for (const bad of NEVER) assert.ok(!body.includes(bad), `se ve "${bad}" tras ordenar`);
    } finally {
      await mode(page, "automatic").catch(() => {});
      await page.close();
    }
  });
});
