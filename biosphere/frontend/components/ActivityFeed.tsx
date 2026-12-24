"use client";

import { useResource } from "@/lib/api";
import { dateTime } from "@/lib/format";
import type { Activity } from "@/lib/types";

import { Dot, Empty, Failure, Loading, type Tone } from "./primitives";
import { useGreenhousePath } from "./session";

const TONE: Record<string, Tone> = { info: "neutral", warning: "amber", critical: "red", user: "green" };

export function ActivityFeed({ limit = 14, timezone }: { limit?: number; timezone?: string }) {
  const path = useGreenhousePath(`/activity?limit=${limit}`);
  const { data, error, loading, reload } = useResource<Activity[]>(path, 15_000);

  if (error) return <Failure message={error} onRetry={reload} />;
  if (loading && !data) return <Loading lines={5} />;
  if (!data?.length) return <Empty>Todavía no hay actividad registrada.</Empty>;

  return (
    <ol className="divide-y divide-line/70">
      {data.map((entry, index) => (
        <li key={`${entry.ts}-${index}`} className="flex gap-3 py-2">
          <Dot tone={TONE[entry.severity] ?? "neutral"} />
          <div className="min-w-0 flex-1">
            <p className="text-small">{entry.title}</p>
            {entry.detail ? <p className="text-micro text-muted">{entry.detail}</p> : null}
          </div>
          <time className="tabular shrink-0 text-micro text-muted" dateTime={entry.ts}>
            {dateTime(entry.ts, timezone)}
          </time>
        </li>
      ))}
    </ol>
  );
}
