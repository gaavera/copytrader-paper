/** Formato en español: coma decimal, miles con punto y horas en la zona del invernadero. */

export function number(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return value.toLocaleString("es-ES", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** Un valor que no es un número no es un porcentaje: antes salía «— %», que parece una medida. */
export function percent(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${number(100 * value, digits)} %`;
}

/**
 * Diferencia con signo. El menos es el tipográfico U+2212 y no el guion: medido en Inter, el más y
 * el menos tipográfico ocupan lo mismo (23,36 px a 40 px de cuerpo) y el guion ASCII es casi la
 * mitad, así que en una columna de cifras tabulares el guion desalinearía y este no.
 *
 * Por debajo de media unidad del último decimal el redondeo daría cero, y un cero con signo es
 * mentira: se escribe ±0 para decir que la diferencia no se resuelve con los decimales que se
 * muestran.
 */
export function signed(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const text = number(Math.abs(value), digits);
  if (Math.abs(value) < 10 ** -digits / 2) return `±${text}`;
  return `${value > 0 ? "+" : "−"}${text}`;
}

/** Una marca de tiempo que no se puede leer se dice como lo que es, no como «Invalid Date». */
function instant(ts: string | null | undefined): Date | null {
  if (!ts) return null;
  const parsed = new Date(ts);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export function time(ts: string | null | undefined, timezone?: string): string {
  const moment = instant(ts);
  if (!moment) return "—";
  return moment.toLocaleTimeString("es-ES", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: timezone,
  });
}

export function dateTime(ts: string | null | undefined, timezone?: string): string {
  const moment = instant(ts);
  if (!moment) return "—";
  return moment.toLocaleString("es-ES", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: timezone,
  });
}

/** El mediodía UTC evita que la zona horaria del navegador mueva la fecha un día arriba o abajo. */
export function day(iso: string | null | undefined): string {
  const moment = instant(iso ? `${iso}T12:00:00Z` : null);
  if (!moment) return "—";
  return moment.toLocaleDateString("es-ES", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

/**
 * Antigüedad de una lectura. Una marca en el futuro se dice como tal en vez de enseñar «hace 0 s»:
 * si el reloj de una pasarela va adelantado, eso es justo lo que hay que ver.
 */
export function ago(ts: string | null | undefined, reference = Date.now()): string {
  const moment = instant(ts);
  if (!moment) return "sin datos";
  const seconds = Math.round((reference - moment.getTime()) / 1000);
  if (seconds < -60) return "con el reloj adelantado";
  if (seconds < 0) return "hace 0 s";
  if (seconds < 60) return `hace ${seconds} s`;
  if (seconds < 3600) return `hace ${Math.round(seconds / 60)} min`;
  if (seconds < 86400) return `hace ${Math.round(seconds / 3600)} h`;
  return `hace ${Math.round(seconds / 86400)} días`;
}

export function duration(hours: number): string {
  if (!Number.isFinite(hours)) return "—";
  if (hours < 1 / 60) return "0 min";
  if (hours < 1) return `${Math.round(hours * 60)} min`;
  return `${number(hours, 1)} h`;
}
