"use client";

import { useState } from "react";

import { Chart } from "@/components/Chart";
import { Button, Cell, Failure, Loading, Row, Section, Table } from "@/components/primitives";
import { useGreenhousePath, useSession } from "@/components/session";
import { useResource } from "@/lib/api";
import { dateTime, number, percent } from "@/lib/format";
import type { Series, Statistic } from "@/lib/types";

const ESTIMATES = [
  { quantity: "biomass", label: "Biomasa estimada" },
  { quantity: "growth_rate", label: "Velocidad de crecimiento" },
  { quantity: "transpiration", label: "Transpiración" },
  { quantity: "leaf_area_index", label: "Índice de área foliar" },
  { quantity: "water_stress", label: "Estrés hídrico" },
  { quantity: "fungal_risk", label: "Riesgo ambiental de hongos" },
];

export default function Analytics() {
  const { snapshot, greenhouseId } = useSession();
  const [days, setDays] = useState(7);
  const [quantity, setQuantity] = useState("biomass");
  const stats = useResource<Statistic[]>(useGreenhousePath(`/statistics?days=${days}`), 0);
  const estimate = useResource<Series>(useGreenhousePath(`/estimates?quantity=${quantity}&hours=${24 * days}`), 0);
  const zone = snapshot.data?.greenhouse.timezone;

  const points = (estimate.data?.points ?? []).map((point) => ({
    x: dateTime(point.ts, zone),
    avg: point.avg,
  }));

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-serif text-2xl">Analítica</h1>
          <p className="mt-1 text-small text-muted">
            Estadística descriptiva de las lecturas y series de los modelos. Las lecturas se remuestrean cada
            cinco minutos para que todas las variables pesen lo mismo.
          </p>
        </div>
        <div className="flex items-end gap-3">
          <div>
            <span className="label">Periodo</span>
            <div className="mt-1 flex gap-1">
              {[1, 7, 30].map((value) => (
                <Button key={value} variant={days === value ? "secondary" : "quiet"} onClick={() => setDays(value)}>
                  {value === 1 ? "24 h" : `${value} días`}
                </Button>
              ))}
            </div>
          </div>
          {greenhouseId ? (
            <a
              className="rounded-sm border border-line-strong bg-surface px-2.5 py-1 text-small hover:bg-canvas"
              href={`/api/v1/greenhouses/${greenhouseId}/export.csv?days=${days}`}
            >
              Descargar CSV
            </a>
          ) : null}
        </div>
      </header>

      <Section
        title="Resumen estadístico"
        description="Media, extremos, desviación típica, tiempo dentro del rango del cultivo y disponibilidad del sensor."
      >
        {stats.error ? <Failure message={stats.error} onRetry={stats.reload} /> : null}
        {stats.data ? (
          <Table head={["Variable", "Media", "Mínimo", "Máximo", "Desv. típica", "En rango", "Disponibilidad", "Lecturas"]}>
            {stats.data.map((item) => (
              <Row key={item.variable}>
                <Cell align="left">
                  {item.label} <span className="text-micro text-muted">{item.unit}</span>
                </Cell>
                <Cell className="tabular">{number(item.mean, 2)}</Cell>
                <Cell className="tabular text-muted">{number(item.minimum, 2)}</Cell>
                <Cell className="tabular text-muted">{number(item.maximum, 2)}</Cell>
                <Cell className="tabular text-muted">{number(item.deviation, 2)}</Cell>
                <Cell className="tabular">{item.in_target === null ? "—" : percent(item.in_target, 0)}</Cell>
                <Cell className={`tabular ${item.availability < 0.98 ? "text-amber" : "text-muted"}`}>
                  {percent(item.availability, 1)}
                </Cell>
                <Cell className="tabular text-muted">{item.count}</Cell>
              </Row>
            ))}
          </Table>
        ) : (
          <Loading lines={6} />
        )}
        <p className="mt-2 text-micro text-muted">
          «En rango» compara con el objetivo correspondiente a cada hora, de día o de noche. Las variables sin
          rango agronómico definido no se evalúan.
        </p>
      </Section>

      <Section
        title="Series de los modelos"
        description="Magnitudes estimadas, no medidas: se dibujan con línea discontinua."
        aside={
          <select className="field" value={quantity} onChange={(event) => setQuantity(event.target.value)}>
            {ESTIMATES.map((item) => (
              <option key={item.quantity} value={item.quantity}>
                {item.label}
              </option>
            ))}
          </select>
        }
      >
        {estimate.data ? (
          <Chart
            data={points}
            height={260}
            unit={estimate.data.unit}
            series={[{ key: "avg", name: ESTIMATES.find((e) => e.quantity === quantity)?.label ?? quantity, kind: "estimated" }]}
          />
        ) : (
          <Loading lines={5} />
        )}
      </Section>
    </div>
  );
}
