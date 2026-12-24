/** Formato en español: coma decimal, miles con punto y horas en la zona del invernadero. */

export function number(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return value.toLocaleString("es-ES", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function percent(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined) return "—";
  return `${number(100 * value, digits)} %`;
}

export function signed(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined) return "—";
  const text = number(Math.abs(value), digits);
  if (Math.abs(value) < 10 ** -digits / 2) return `=${text}`.replace("=", "±");
  return `${value > 0 ? "+" : "−"}${text}`;
}

export function time(ts: string | null | undefined, timezone?: string): string {
  if (!ts) return "—";
  return new Date(ts).toLocaleTimeString("es-ES", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: timezone,
  });
}

export function dateTime(ts: string | null | undefined, timezone?: string): string {
  if (!ts) return "—";
  return new Date(ts).toLocaleString("es-ES", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: timezone,
  });
}

export function day(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("es-ES", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function ago(ts: string | null | undefined, reference = Date.now()): string {
  if (!ts) return "sin datos";
  const seconds = Math.max(0, Math.round((reference - new Date(ts).getTime()) / 1000));
  if (seconds < 60) return `hace ${seconds} s`;
  if (seconds < 3600) return `hace ${Math.round(seconds / 60)} min`;
  if (seconds < 86400) return `hace ${Math.round(seconds / 3600)} h`;
  return `hace ${Math.round(seconds / 86400)} días`;
}

export function duration(hours: number): string {
  if (hours < 1 / 60) return "0 min";
  if (hours < 1) return `${Math.round(hours * 60)} min`;
  return `${number(hours, 1)} h`;
}
