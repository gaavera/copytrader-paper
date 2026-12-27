"use client";

import { Chart } from "@/components/Chart";
import { Recommendations } from "@/components/Recommendations";
import {
  Badge,
  Cell,
  Empty,
  Failure,
  Figure,
  Loading,
  Row,
  Section,
  Table,
} from "@/components/primitives";
import { useGreenhousePath, useSession } from "@/components/session";
import { useResource } from "@/lib/api";
import { dateTime, number, percent } from "@/lib/format";
import type { Activity, ModelCard, Projection } from "@/lib/types";

export default function Intelligence() {
  const { snapshot } = useSession();
  const projection = useResource<Projection>(useGreenhousePath("/projection"), 0);
  const anomalies = useResource<Activity[]>(useGreenhousePath("/anomalies"), 60_000);
  const models = useResource<ModelCard[]>("/models", 0);

  const zone = snapshot.data?.greenhouse.timezone;
  const bands = (projection.data?.biomass ?? []).map((band) => ({
    x: dateTime(band.ts, zone),
    median: band.median,
    low: band.low,
    high: band.high,
  }));

  return (
    <div className="space-y-8">
      <header>
        <h1 className="font-serif text-2xl">Inteligencia</h1>
        <p className="mt-1 text-small text-muted">
          Todo lo de esta pantalla es salida de un modelo, no una medida. Las predicciones se dibujan con
          línea discontinua y se acompañan de su intervalo.
        </p>
      </header>

      <Section
        title="Proyección del cultivo"
        description="Se repite la simulación con varios tiempos sintéticos partiendo del estado actual; la banda recoge esa variación."
        aside={
          projection.data ? (
            <>
              <Badge tone="amber">Predicción</Badge>
              <span>{projection.data.members} escenarios</span>
            </>
          ) : null
        }
      >
        {projection.error ? <Failure message={projection.error} onRetry={projection.reload} /> : null}
        {projection.loading && !projection.data ? <Loading lines={6} /> : null}
        {projection.data ? (
          <>
            <div className="mb-6 grid gap-x-8 gap-y-5 sm:grid-cols-2 lg:grid-cols-4">
              <Figure
                label="Crecimiento diario"
                value={number(projection.data.daily_growth.median, 1)}
                unit="g MS/m²·d"
                note={`entre ${number(projection.data.daily_growth.low, 1)} y ${number(projection.data.daily_growth.high, 1)}`}
              />
              {/* Sin cifra cuando queda demasiado para que extrapolar signifique algo: el hueco
                  con su motivo dice más que un número con un 60 % de error. */}
              <Figure
                label="Cosecha estimada"
                value={
                  projection.data.fresh_yield ? number(projection.data.fresh_yield.median, 1) : "—"
                }
                unit={projection.data.fresh_yield ? "kg/m²" : ""}
                note={
                  projection.data.fresh_yield
                    ? `para el ${dateTime(projection.data.harvest_on, zone)}`
                    : projection.data.fresh_yield_note
                }
              />
              <Figure
                label="Riesgo de estrés hídrico"
                value={percent(projection.data.water_stress_risk, 0)}
                note="escenarios con estrés apreciable"
              />
              <Figure
                label="Riesgo ambiental de hongos"
                value={number(projection.data.fungal_risk, 2)}
                note="índice de 0 a 1, sin calibrar"
              />
            </div>
            <Chart
              data={bands}
              height={260}
              unit="g MS/m²"
              series={[
                { key: "high", name: "Intervalo", kind: "band", bandKeys: ["low", "high"], color: "#386b52" },
                { key: "median", name: "Biomasa prevista (mediana)", kind: "estimated" },
              ]}
            />
            <ul className="mt-4 space-y-1 border-t border-line pt-3 text-micro text-muted">
              <li>Método: {projection.data.method}</li>
              {projection.data.limitations.map((limit) => (
                <li key={limit}>Limitación: {limit}</li>
              ))}
            </ul>
          </>
        ) : null}
      </Section>

      <Section title="Recomendaciones" description="Reglas deterministas con su evidencia; ninguna actúa sola.">
        <Recommendations />
      </Section>

      <Section
        title="Anomalías detectadas"
        description="Lecturas descartadas por rango, velocidad de cambio o valor congelado."
      >
        {anomalies.error ? <Failure message={anomalies.error} onRetry={anomalies.reload} /> : null}
        {anomalies.data?.length ? (
          <Table head={["Momento", "Sensor y motivo", "Detalle"]}>
            {anomalies.data.map((item, index) => (
              <Row key={index}>
                <Cell align="left" className="tabular text-muted">
                  {dateTime(item.ts, zone)}
                </Cell>
                <Cell align="left">{item.title}</Cell>
                <Cell className="text-muted">{item.detail}</Cell>
              </Row>
            ))}
          </Table>
        ) : (
          <Empty>Sin anomalías recientes.</Empty>
        )}
      </Section>

      <Section
        title="Modelos"
        description="Qué hay en marcha, con qué se valida y qué falta. No se publica ninguna métrica que no se haya medido."
      >
        {models.data ? (
          <div className="space-y-4">
            {models.data.map((model) => (
              <article key={model.name} className="border-l-2 border-line pl-3">
                <header className="flex flex-wrap items-baseline gap-x-3">
                  <h3 className="text-small font-medium">{model.name}</h3>
                  <Badge tone={model.status === "active" ? "green" : "neutral"}>
                    {model.status === "active" ? `En uso · ${model.version}` : "Pendiente"}
                  </Badge>
                  <span className="text-micro text-muted">{model.kind}</span>
                </header>
                <dl className="mt-1 grid gap-x-6 gap-y-0.5 text-small sm:grid-cols-[7rem_1fr]">
                  <dt className="label">Entradas</dt>
                  <dd className="text-muted">{model.inputs}</dd>
                  <dt className="label">Salida</dt>
                  <dd className="text-muted">{model.target}</dd>
                  <dt className="label">Validación</dt>
                  <dd className="text-muted">{model.validation}</dd>
                  <dt className="label">Límites</dt>
                  <dd className="text-muted">{model.limitations}</dd>
                </dl>
              </article>
            ))}
          </div>
        ) : (
          <Loading lines={6} />
        )}
      </Section>
    </div>
  );
}
