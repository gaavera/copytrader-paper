"use client";

import { useResource } from "@/lib/api";
import type { Recommendation } from "@/lib/types";

import { Badge, Empty, Failure, Loading } from "./primitives";
import { CONFIDENCE, PRIORITY } from "./status";
import { useGreenhousePath } from "./session";

export function Recommendations({ compact = false }: { compact?: boolean }) {
  const path = useGreenhousePath("/recommendations");
  const { data, error, loading, reload } = useResource<Recommendation[]>(path, 30_000);

  if (error) return <Failure message={error} onRetry={reload} />;
  if (loading && !data) return <Loading lines={4} />;
  if (!data?.length) return <Empty>Sin recomendaciones: las variables están dentro de lo previsto.</Empty>;

  return (
    <ol className="divide-y divide-line/70">
      {data.slice(0, compact ? 3 : undefined).map((item) => (
        <li key={item.key} className="py-3 first:pt-0">
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <Badge tone={PRIORITY[item.priority].tone}>Prioridad {PRIORITY[item.priority].label}</Badge>
            <p className="text-small font-medium">{item.problem}</p>
          </div>
          <dl className="mt-2 grid gap-x-6 gap-y-1 text-small sm:grid-cols-[7rem_1fr]">
            <dt className="label">Evidencia</dt>
            <dd className="text-muted">{item.evidence}</dd>
            <dt className="label">Acción</dt>
            <dd>{item.action}</dd>
            <dt className="label">Efecto</dt>
            <dd className="text-muted">{item.impact}</dd>
            {item.saving ? (
              <>
                <dt className="label">Ahorro</dt>
                <dd className="text-muted">{item.saving}</dd>
              </>
            ) : null}
            <dt className="label">Confianza</dt>
            <dd className="text-muted">
              {CONFIDENCE[item.confidence]} · {item.confidence_reason}
            </dd>
          </dl>
          {!compact ? (
            <p className="mt-2 text-micro text-muted">
              Una recomendación no actúa por sí sola: aplícala desde Automatización.
            </p>
          ) : null}
        </li>
      ))}
    </ol>
  );
}
