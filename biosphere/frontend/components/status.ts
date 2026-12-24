import type { Severity, SensorOut } from "@/lib/types";
import type { Tone } from "./primitives";

export const SENSOR_STATUS: Record<SensorOut["status"], { label: string; tone: Tone }> = {
  ok: { label: "Correcto", tone: "green" },
  suspect: { label: "Sospechoso", tone: "amber" },
  fault: { label: "Avería", tone: "red" },
  stale: { label: "Sin actualizar", tone: "red" },
  offline: { label: "Sin datos", tone: "neutral" },
  disabled: { label: "Desactivado", tone: "neutral" },
};

export const SEVERITY: Record<Severity, { label: string; tone: Tone }> = {
  info: { label: "Información", tone: "neutral" },
  warning: { label: "Aviso", tone: "amber" },
  critical: { label: "Crítica", tone: "red" },
};

export const PRIORITY: Record<string, { label: string; tone: Tone }> = {
  high: { label: "Alta", tone: "red" },
  medium: { label: "Media", tone: "amber" },
  low: { label: "Baja", tone: "neutral" },
};

export const CONFIDENCE: Record<string, string> = { high: "alta", medium: "media", low: "baja" };
