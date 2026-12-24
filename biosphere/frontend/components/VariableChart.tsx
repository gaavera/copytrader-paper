"use client";

import { useState } from "react";

import { useResource } from "@/lib/api";
import { time } from "@/lib/format";
import type { Series } from "@/lib/types";

import { Chart } from "./Chart";
import { Button, Failure, Loading } from "./primitives";
import { useGreenhousePath } from "./session";

const RANGES = [
  { hours: 6, label: "6 h" },
  { hours: 24, label: "24 h" },
  { hours: 168, label: "7 d" },
  { hours: 720, label: "30 d" },
];

export function VariableChart({
  variable,
  label,
  target,
  timezone,
  height = 230,
}: {
  variable: string;
  label: string;
  target?: [number, number] | null;
  timezone?: string;
  height?: number;
}) {
  const [hours, setHours] = useState(24);
  const path = useGreenhousePath(`/series?variable=${variable}&hours=${hours}`);
  const { data, error, loading, reload } = useResource<Series>(path, 60_000);

  const points = (data?.points ?? []).map((point) => ({
    x: hours > 48
      ? new Date(point.ts).toLocaleDateString("es-ES", { day: "2-digit", month: "short", timeZone: timezone })
      : time(point.ts, timezone),
    avg: point.avg,
    min: point.min,
    max: point.max,
  }));

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-small">
          {label}
          {data ? <span className="ml-2 text-micro text-muted">{data.unit}</span> : null}
        </p>
        <div className="flex gap-1">
          {RANGES.map((range) => (
            <Button
              key={range.hours}
              variant={range.hours === hours ? "secondary" : "quiet"}
              onClick={() => setHours(range.hours)}
            >
              {range.label}
            </Button>
          ))}
        </div>
      </div>
      {error ? <Failure message={error} onRetry={reload} /> : null}
      {loading && !data ? (
        <Loading lines={4} />
      ) : (
        <Chart
          data={points}
          height={height}
          unit={data?.unit}
          reference={target ?? null}
          series={[
            { key: "avg", name: "Media medida", kind: "measured" },
            { key: "min", name: "Mínimo", color: "#cfd6d0" },
            { key: "max", name: "Máximo", color: "#cfd6d0" },
          ]}
        />
      )}
      <p className="mt-1 text-micro text-muted">
        Franja verde: rango recomendado para el cultivo. Agregado cada{" "}
        {data ? Math.round(data.bucket_seconds / 60) : "—"} min a partir de lecturas simuladas.
      </p>
    </div>
  );
}
