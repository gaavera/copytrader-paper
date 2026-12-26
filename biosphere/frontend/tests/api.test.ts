/**
 * Lo que el usuario lee cuando la API dice que no.
 *
 * Un mensaje de error es parte de la interfaz, y aquí había dos que no lo parecían: una respuesta
 * de error sin `detail` enseñaba literalmente la palabra «undefined», y un error de validación de
 * FastAPI volcaba su JSON crudo con `loc`, `msg` y `type`. Las dos cosas son lo mismo: dar por
 * supuesto el cuerpo que manda el servidor.
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { ApiError, readDetail } from "../lib/api.ts";

describe("mensajes de error", () => {
  it("usa el detalle cuando la aplicación lo manda escrito", () => {
    assert.equal(readDetail({ detail: "El invernadero no existe" }, 404), "El invernadero no existe");
  });

  it("no enseña la palabra «undefined» cuando el cuerpo no trae detalle", () => {
    assert.equal(readDetail({ error: "algo" }, 500), "Error 500");
    assert.equal(readDetail({}, 503), "Error 503");
    assert.notEqual(readDetail({ error: "algo" }, 500), "undefined");
  });

  it("aguanta un cuerpo que no es un objeto", () => {
    for (const raro of [null, "texto suelto", 42, []]) {
      assert.equal(readDetail(raro, 502), "Error 502", `readDetail(${JSON.stringify(raro)})`);
    }
  });

  it("traduce la validación de FastAPI a una frase, en vez de volcar su JSON", () => {
    const body = {
      detail: [
        { loc: ["body", "days"], msg: "Input should be less than or equal to 30", type: "less_than_equal" },
      ],
    };
    const text = readDetail(body, 422);
    assert.equal(text, "days: Input should be less than or equal to 30");
    assert.ok(!text.includes("{"), "no debe quedar JSON a la vista");
    assert.ok(!text.includes("less_than_equal"), "el tipo interno no le dice nada a nadie");
  });

  it("junta varios fallos de validación", () => {
    const body = {
      detail: [
        { loc: ["body", "days"], msg: "demasiados días" },
        { loc: ["body", "crop"], msg: "cultivo desconocido" },
      ],
    };
    assert.equal(readDetail(body, 422), "days: demasiados días; crop: cultivo desconocido");
  });

  it("sobrevive a una lista de validación con la forma cambiada", () => {
    // Si FastAPI cambiase el formato, lo que no puede pasar es que la pantalla se quede en blanco.
    assert.equal(readDetail({ detail: [{ msg: "sin sitio" }] }, 422), "sin sitio");
    assert.equal(readDetail({ detail: [{ loc: ["body"] }] }, 422), "body: valor no válido");
    assert.equal(readDetail({ detail: ["texto suelto"] }, 422), "Error 422");
    assert.equal(readDetail({ detail: [] }, 422), "Error 422");
  });

  it("un detalle vacío no es un mensaje", () => {
    assert.equal(readDetail({ detail: "" }, 500), "Error 500");
    assert.equal(readDetail({ detail: "   " }, 500), "Error 500");
  });
});

describe("ApiError", () => {
  it("lleva el código para que quien lo captura pueda distinguir un 404 de un 500", () => {
    const error = new ApiError(404, "no está");
    assert.equal(error.status, 404);
    assert.equal(error.message, "no está");
    assert.equal(error.name, "ApiError");
    assert.ok(error instanceof Error);
  });
});
