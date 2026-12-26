"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export class ApiError extends Error {
  readonly name = "ApiError";
  readonly status: number;

  // El campo se declara y se asigna a mano en vez de usar un parámetro de constructor con
  // modificador: así el fichero sigue siendo TypeScript «borrable», que es lo que Node puede
  // ejecutar quitando los tipos, y los tests corren sin compilar nada.
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/**
 * Convierte el cuerpo de un error en algo que una persona pueda leer.
 *
 * FastAPI contesta de dos maneras. A los errores que levanta la aplicación les pone un `detail` de
 * texto, que vale tal cual. A los de validación les pone una lista de objetos con `loc`, `msg` y
 * `type`; volcarla con JSON.stringify enseñaba al usuario el JSON crudo, así que se arma una frase
 * con el campo y el motivo. Y si el cuerpo no trae `detail`, antes se enseñaba literalmente la
 * palabra «undefined»: ahora se queda el código, que al menos es cierto.
 */
export function readDetail(body: unknown, status: number): string {
  const fallback = `Error ${status}`;
  if (typeof body !== "object" || body === null) return fallback;
  const detail = (body as { detail?: unknown }).detail;
  if (typeof detail === "string" && detail.trim() !== "") return detail;
  if (Array.isArray(detail)) {
    const parts = detail
      .filter((item): item is { loc?: unknown[]; msg?: string } => typeof item === "object" && item !== null)
      .map((item) => {
        const field = Array.isArray(item.loc) ? item.loc.filter((p) => typeof p === "string").at(-1) : null;
        const why = typeof item.msg === "string" ? item.msg : "valor no válido";
        return field ? `${field}: ${why}` : why;
      });
    if (parts.length > 0) return parts.join("; ");
  }
  return fallback;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    ...init,
    credentials: "same-origin",
    headers: { "content-type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    let detail = `Error ${response.status}`;
    try {
      detail = readDetail(await response.json(), response.status);
    } catch {
      /* respuesta sin cuerpo JSON */
    }
    throw new ApiError(response.status, detail);
  }
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T);
}

export const api = {
  get: <T,>(path: string) => request<T>(path),
  post: <T,>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) }),
  put: <T,>(path: string, body: unknown) =>
    request<T>(path, { method: "PUT", body: JSON.stringify(body) }),
  patch: <T,>(path: string, body: unknown) =>
    request<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
  delete: <T,>(path: string) => request<T>(path, { method: "DELETE" }),
};

export interface Resource<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  updatedAt: number | null;
  reload: () => void;
}

/**
 * Lee un recurso y, si se indica `intervalMs`, lo refresca mientras la pestaña esté visible.
 * Se usa sondeo en lugar de eventos en tiempo real: el motor avanza cada pocos segundos y así
 * el cliente se recupera solo de cualquier corte.
 */
export function useResource<T>(path: string | null, intervalMs = 0): Resource<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(path !== null);
  const [updatedAt, setUpdatedAt] = useState<number | null>(null);
  const [tick, setTick] = useState(0);
  const current = useRef(path);
  // Número de orden de cada petición. Sin él, dos sondeos solapados se resuelven en el orden en que
  // contesta el servidor y no en el que se pidieron: una respuesta lenta puede llegar después de una
  // posterior y dejar en pantalla datos más viejos que los que ya se habían mostrado.
  const latest = useRef(0);

  const reload = useCallback(() => setTick((value) => value + 1), []);

  useEffect(() => {
    if (path === null) {
      setData(null);
      setLoading(false);
      return;
    }
    if (current.current !== path) {
      current.current = path;
      setData(null);
      setLoading(true);
    }
    let cancelled = false;
    const load = async () => {
      const mine = ++latest.current;
      try {
        const body = await api.get<T>(path);
        if (!cancelled && mine === latest.current) {
          setData(body);
          setError(null);
          setUpdatedAt(Date.now());
        }
      } catch (caught) {
        if (!cancelled && mine === latest.current) {
          setError(caught instanceof Error ? caught.message : "Error inesperado");
        }
      } finally {
        if (!cancelled && mine === latest.current) setLoading(false);
      }
    };
    void load();
    if (intervalMs <= 0) return () => void (cancelled = true);
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, intervalMs);
    const onVisible = () => {
      if (document.visibilityState === "visible") void load();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [path, intervalMs, tick]);

  return { data, error, loading, updatedAt, reload };
}
