/**
 * Lo que la interfaz escribe cuando el dato no es un número.
 *
 * Estas funciones son el último filtro antes de que una cifra llegue a los ojos de alguien, y su
 * trabajo de verdad no es dar formato: es no aparentar una medida que no existe. Un «— %» o un
 * «−—» parecen valores. «Invalid Date» no está ni en español. Los tres estaban ahí.
 *
 *     node --test --experimental-strip-types tests/
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { ago, dateTime, day, duration, number, percent, signed, time } from "../lib/format.ts";

describe("cifras", () => {
  it("escribe en español, con coma decimal", () => {
    assert.equal(number(1234.56, 2), "1234,56");
    assert.equal(number(0.5), "0,5");
  });

  it("no inventa un número donde no lo hay", () => {
    for (const nothing of [null, undefined, NaN, Infinity, -Infinity]) {
      assert.equal(number(nothing), "—", `number(${String(nothing)})`);
      assert.equal(percent(nothing), "—", `percent(${String(nothing)})`);
      assert.equal(signed(nothing), "—", `signed(${String(nothing)})`);
    }
  });

  it("un porcentaje ausente no se escribe «— %», que parece una medida", () => {
    assert.equal(percent(NaN), "—");
    assert.notEqual(percent(NaN), "— %");
  });

  it("un valor ausente con signo no se escribe «−—», que parece un número negativo", () => {
    assert.equal(signed(NaN), "—");
    assert.notEqual(signed(NaN), "−—");
  });

  it("convierte la fracción a porcentaje", () => {
    assert.equal(percent(0.42), "42 %");
    assert.equal(percent(0.4237, 1), "42,4 %");
  });
});

describe("diferencias con signo", () => {
  it("usa el menos tipográfico, que en Inter mide lo mismo que el más", () => {
    assert.equal(signed(1.5), "+1,5");
    assert.equal(signed(-1.5), "−1,5");
    assert.equal(signed(-1.5).codePointAt(0), 0x2212); // no el guion ASCII, que es más estrecho
    assert.equal(signed(1.5).codePointAt(0), 0x2b);
  });

  it("no escribe un cero con signo: lo que no se resuelve con los decimales se dice con ±", () => {
    assert.equal(signed(0), "±0,0");
    assert.equal(signed(0.02), "±0,0");
    assert.equal(signed(-0.02), "±0,0");
    assert.equal(signed(0.06), "+0,1"); // ya por encima de media unidad del último decimal
  });
});

describe("tiempos", () => {
  const momento = "2026-04-15T08:30:00Z";

  it("respeta la zona horaria que se le pasa, que es la del invernadero y no la del navegador", () => {
    assert.equal(time(momento, "UTC"), "08:30");
    assert.equal(time(momento, "Europe/Madrid"), "10:30");
  });

  it("no escribe «Invalid Date», que además está en inglés", () => {
    for (const basura of ["no es fecha", "2026-13-45", "", null, undefined]) {
      assert.equal(time(basura), "—", `time(${JSON.stringify(basura)})`);
      assert.equal(dateTime(basura), "—", `dateTime(${JSON.stringify(basura)})`);
      assert.equal(day(basura), "—", `day(${JSON.stringify(basura)})`);
    }
  });

  it("una fecha sin hora no se mueve de día por la zona horaria", () => {
    // Se lee a mediodía UTC justamente para esto: con las 00:00 habría cambiado de día al oeste.
    assert.match(day("2026-04-15"), /15 abr/);
  });
});

describe("antigüedad de una lectura", () => {
  const ahora = Date.parse("2026-04-15T12:00:00Z");
  const hace = (segundos: number) => new Date(ahora - segundos * 1000).toISOString();

  it("elige la unidad según cuánto hace", () => {
    assert.equal(ago(hace(5), ahora), "hace 5 s");
    assert.equal(ago(hace(120), ahora), "hace 2 min");
    assert.equal(ago(hace(7200), ahora), "hace 2 h");
    assert.equal(ago(hace(172800), ahora), "hace 2 días");
  });

  it("sin marca de tiempo no hay antigüedad, hay falta de datos", () => {
    assert.equal(ago(null, ahora), "sin datos");
    assert.equal(ago("basura", ahora), "sin datos");
  });

  it("un reloj adelantado se dice, no se disimula con «hace 0 s»", () => {
    // Antes se recortaba a cero, que es justo lo que oculta el problema: si la pasarela manda
    // lecturas con una hora por delante, eso hay que verlo.
    assert.equal(ago(hace(-600), ahora), "con el reloj adelantado");
    assert.equal(ago(hace(-10), ahora), "hace 0 s"); // unos segundos son deriva normal de reloj
  });
});

describe("duraciones", () => {
  it("pasa a minutos lo que no llega a una hora", () => {
    assert.equal(duration(0.5), "30 min");
    assert.equal(duration(2.25), "2,3 h");
    assert.equal(duration(0), "0 min");
  });

  it("no da formato a lo que no es un número", () => {
    assert.equal(duration(NaN), "—");
    assert.equal(duration(Infinity), "—");
  });
});
