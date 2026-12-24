"use client";

import { useState } from "react";

import { Chart } from "@/components/Chart";
import { Button, Cell, Failure, Loading, Row, Section, Table } from "@/components/primitives";
import { useGreenhousePath, useSession } from "@/components/session";
import { api, useResource } from "@/lib/api";
import { number } from "@/lib/format";
import type { CropSummary, Scenario, Strategy, TwinResult } from "@/lib/types";

const BASE: Scenario = {
  strategy: "conventional",
  outdoor_temperature: 18,
  outdoor_humidity: 65,
  solar_peak: 700,
  wind: 2.5,
  co2: 420,
  initial_moisture: 55,
  irrigations_per_day: 6,
  ventilation: 30,
  lighting_hours: 0,
  nutrient_ec: 3,
  initial_biomass: 0.25,
};

const CONTROLS: {
  key: keyof Scenario;
  label: string;
  unit: string;
  min: number;
  max: number;
  step: number;
  digits?: number;
  onlyConventional?: boolean;
}[] = [
  { key: "outdoor_temperature", label: "Temperatura exterior media", unit: "°C", min: -5, max: 42, step: 1 },
  { key: "outdoor_humidity", label: "Humedad exterior media", unit: "%", min: 15, max: 95, step: 1 },
  { key: "solar_peak", label: "Radiación a mediodía", unit: "W/m²", min: 50, max: 1050, step: 25 },
  { key: "wind", label: "Viento", unit: "m/s", min: 0.2, max: 12, step: 0.2 },
  { key: "nutrient_ec", label: "EC de la solución de riego", unit: "mS/cm", min: 0.6, max: 6, step: 0.1 },
  { key: "initial_biomass", label: "Biomasa inicial", unit: "kg MS/m²", min: 0.005, max: 3, step: 0.005, digits: 3 },
  { key: "irrigations_per_day", label: "Riegos al día (convencional)", unit: "", min: 0, max: 24, step: 1, onlyConventional: true },
  { key: "ventilation", label: "Apertura diurna fija (convencional)", unit: "%", min: 0, max: 100, step: 5, onlyConventional: true },
  { key: "lighting_hours", label: "Horas de lámpara (convencional)", unit: "h", min: 0, max: 16, step: 1, onlyConventional: true },
];

export default function DigitalTwin() {
  const { snapshot, canOperate } = useSession();
  const crops = useResource<CropSummary[]>("/crops", 0);
  const optimisePath = useGreenhousePath("/optimise");
  const [crop, setCrop] = useState<string>("");
  const [days, setDays] = useState<1 | 7 | 30>(7);
  const [scenario, setScenario] = useState<Scenario>(BASE);
  const [results, setResults] = useState<TwinResult[] | null>(null);
  const [strategies, setStrategies] = useState<Strategy[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const slug = crop || snapshot.data?.cycle.slug || crops.data?.[0]?.slug || "";

  async function run() {
    setBusy("twin");
    setError(null);
    try {
      setResults(
        await api.post<TwinResult[]>("/twin", {
          crop: slug,
          days,
          scenarios: [
            { ...scenario, strategy: "conventional" },
            { ...scenario, strategy: "automatic" },
          ],
        }),
      );
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo simular");
    } finally {
      setBusy(null);
    }
  }

  async function optimise() {
    if (!optimisePath) return;
    setBusy("optimise");
    setError(null);
    try {
      setStrategies(await api.post<Strategy[]>(optimisePath, {}));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo optimizar");
    } finally {
      setBusy(null);
    }
  }

  const [conventional, automatic] = results ?? [];
  const comparison = results
    ? conventional.points.map((point, index) => ({
        x: `${number(point.hour, 0)} h`,
        conventional: point.temperature,
        automatic: automatic.points[index]?.temperature ?? null,
        outdoor: point.outdoor_temperature,
      }))
    : [];
  const growth = results
    ? conventional.points.map((point, index) => ({
        x: `${number(point.hour, 0)} h`,
        conventional: point.growth,
        automatic: automatic.points[index]?.growth ?? null,
      }))
    : [];

  return (
    <div className="space-y-8">
      <header>
        <h1 className="font-serif text-2xl">Gemelo digital</h1>
        <p className="mt-1 text-small text-muted">
          Mismo modelo que el invernadero simulado, con el clima y la estrategia que elijas. Sirve para
          comparar un manejo convencional con el control automático; no es una predicción de tu instalación.
        </p>
      </header>

      {error ? <Failure message={error} /> : null}

      <Section title="Escenario" description="Clima diario medio y manejo. Pulsa simular para calcularlo.">
        <div className="flex flex-wrap items-end gap-4">
          <label className="block">
            <span className="label">Cultivo</span>
            <select className="field mt-1 block" value={slug} onChange={(event) => setCrop(event.target.value)}>
              {(crops.data ?? []).map((item) => (
                <option key={item.slug} value={item.slug}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          <div>
            <span className="label">Horizonte</span>
            <div className="mt-1 flex gap-1">
              {([1, 7, 30] as const).map((value) => (
                <Button
                  key={value}
                  variant={days === value ? "secondary" : "quiet"}
                  onClick={() => setDays(value)}
                >
                  {value === 1 ? "24 h" : `${value} días`}
                </Button>
              ))}
            </div>
          </div>
          <Button variant="primary" disabled={busy !== null || !slug} onClick={() => void run()}>
            {busy === "twin" ? "Simulando…" : "Simular"}
          </Button>
          <Button variant="quiet" disabled={busy !== null} onClick={() => setScenario(BASE)}>
            Restablecer
          </Button>
        </div>

        <div className="mt-6 grid gap-x-8 gap-y-4 md:grid-cols-2 xl:grid-cols-3">
          {CONTROLS.map((control) => (
            <label key={control.key} className="block">
              <span className="flex items-baseline justify-between">
                <span className="label">{control.label}</span>
                <span className="tabular text-small">
                  {number(scenario[control.key] as number, control.digits ?? 1)}{" "}
                  <span className="text-muted">{control.unit}</span>
                </span>
              </span>
              <input
                type="range"
                className="mt-1 w-full accent-[#386b52]"
                min={control.min}
                max={control.max}
                step={control.step}
                value={scenario[control.key] as number}
                onChange={(event) =>
                  setScenario((current) => ({ ...current, [control.key]: Number(event.target.value) }))
                }
              />
            </label>
          ))}
        </div>
      </Section>

      <Section
        title="Esquema del invernadero"
        description="Representación del sistema que se simula: un volumen de aire, un sustrato, el cultivo y los equipos."
      >
        <GreenhouseDiagram />
      </Section>

      {results ? (
        <>
          <Section title="Resultado" description="Escenario A, manejo convencional por horario. Escenario B, control automático.">
            <Table head={["Magnitud", "A · convencional", "B · automático", "Diferencia"]}>
              <Comparison label="Agua aportada" unit="L/m²" a={conventional.totals.water_l} b={automatic.totals.water_l} />
              <Comparison label="Drenaje" unit="L/m²" a={conventional.totals.drainage_l} b={automatic.totals.drainage_l} />
              <Comparison label="Electricidad" unit="kWh/m²" a={conventional.totals.electricity_kwh} b={automatic.totals.electricity_kwh} digits={2} />
              <Comparison label="Calor" unit="kWh/m²" a={conventional.totals.heat_kwh} b={automatic.totals.heat_kwh} digits={2} />
              <Comparison label="Fertilizante" unit="g/m²" a={conventional.totals.fertiliser_g} b={automatic.totals.fertiliser_g} />
              <Comparison label="Crecimiento" unit="g MS/m²" a={conventional.totals.growth_g} b={automatic.totals.growth_g} better="high" />
              <Comparison label="Horas de estrés hídrico" unit="h" a={conventional.totals.water_stress_h} b={automatic.totals.water_stress_h} />
              <Comparison label="Horas de estrés térmico" unit="h" a={conventional.totals.heat_stress_h} b={automatic.totals.heat_stress_h} />
              <Comparison label="Riesgo máximo de hongos" unit="0-1" a={conventional.max_fungal_risk} b={automatic.max_fungal_risk} digits={2} />
              <Comparison label="Coste de operación" unit="€/m²" a={conventional.cost} b={automatic.cost} digits={3} />
            </Table>
            <p className="mt-2 text-micro text-muted">
              Diferencia en verde cuando el control automático mejora. No siempre gana: con noches frías
              puede gastar más calefacción a cambio de más crecimiento.
            </p>
          </Section>

          <Section title="Temperatura" description="Interior de cada escenario frente al exterior.">
            <Chart
              data={comparison}
              height={260}
              unit="°C"
              series={[
                { key: "conventional", name: "A · convencional", color: "#9a6b16" },
                { key: "automatic", name: "B · automático", color: "#386b52" },
                { key: "outdoor", name: "Exterior", color: "#cfd6d0" },
              ]}
            />
          </Section>

          <Section title="Crecimiento acumulado" description="Materia seca producida en cada escenario.">
            <Chart
              data={growth}
              height={220}
              unit="g MS/m²"
              series={[
                { key: "conventional", name: "A · convencional", color: "#9a6b16" },
                { key: "automatic", name: "B · automático", color: "#386b52" },
              ]}
            />
          </Section>
        </>
      ) : (
        <Section title="Resultado" description="Aún no se ha ejecutado ninguna simulación.">
          {busy === "twin" ? <Loading lines={5} /> : <p className="text-small text-muted">Ajusta el escenario y pulsa simular.</p>}
        </Section>
      )}

      <Section
        title="Búsqueda de consignas"
        description="Explora combinaciones de calefacción, riego e iluminación sobre el estado actual del invernadero y las ordena por coste, estrés y crecimiento perdido."
        aside={
          <Button variant="secondary" disabled={!canOperate || busy !== null} onClick={() => void optimise()}>
            {busy === "optimise" ? "Calculando…" : "Explorar"}
          </Button>
        }
      >
        {strategies ? (
          <Table head={["Estrategia", "Coste", "Penalización por estrés", "Crecimiento perdido", "Objetivo", "Por qué"]}>
            {strategies.map((strategy, index) => (
              <Row key={strategy.name} muted={index > 0}>
                <Cell align="left">
                  {index === 0 ? <strong>{strategy.name}</strong> : strategy.name}
                </Cell>
                <Cell className="tabular">{number(strategy.cost, 3)} €/m²</Cell>
                <Cell className="tabular">{number(strategy.stress_penalty, 3)}</Cell>
                <Cell className="tabular">{number(strategy.growth_penalty, 3)}</Cell>
                <Cell className="tabular">{number(strategy.objective, 3)}</Cell>
                <Cell align="left" className="text-muted">
                  {strategy.explanation}
                </Cell>
              </Row>
            ))}
          </Table>
        ) : (
          <p className="text-small text-muted">
            {canOperate
              ? "Tres días simulados por combinación. La mejor opción se explica, no se impone: aplicarla sigue siendo decisión tuya en Automatización."
              : "Tu rol solo permite consultar."}
          </p>
        )}
      </Section>
    </div>
  );
}

function Comparison({
  label,
  unit,
  a,
  b,
  digits = 1,
  better = "low",
}: {
  label: string;
  unit: string;
  a: number;
  b: number;
  digits?: number;
  better?: "low" | "high";
}) {
  const difference = b - a;
  const improves = better === "low" ? difference < 0 : difference > 0;
  return (
    <Row>
      <Cell align="left">
        {label} <span className="text-micro text-muted">{unit}</span>
      </Cell>
      <Cell className="tabular">{number(a, digits)}</Cell>
      <Cell className="tabular">{number(b, digits)}</Cell>
      <Cell className={`tabular ${Math.abs(difference) < 10 ** -digits ? "text-muted" : improves ? "text-green" : "text-amber"}`}>
        {difference > 0 ? "+" : difference < 0 ? "−" : ""}
        {number(Math.abs(difference), digits)}
      </Cell>
    </Row>
  );
}

/** Esquema del sistema modelado, con los equipos en su sitio. Sin adornos: es un diagrama. */
function GreenhouseDiagram() {
  return (
    <svg
      viewBox="0 0 520 250"
      className="h-auto w-full max-w-2xl"
      role="img"
      aria-label="Esquema del invernadero simulado: aire, sustrato, cultivo y equipos"
      fontFamily="var(--font-sans)"
    >
      <path d="M150 200V110l120-50 120 50v90Z" fill="none" stroke="#cfd6d0" strokeWidth="1.4" />
      <rect x="150" y="186" width="240" height="14" fill="#e7efe9" />
      <line x1="150" y1="186" x2="390" y2="186" stroke="#cfd6d0" />

      <path d="M272 61l46 19" stroke="#386b52" strokeWidth="2.4" fill="none" />

      <g stroke="#386b52" strokeWidth="1.4" fill="none">
        <path d="M200 186c0-26-10-34-10-44M250 186c0-28 10-36 10-46M300 186c0-26-10-34-10-44M350 186c0-28 10-36 10-46" />
      </g>
      <g fill="#386b52">
        <circle cx="190" cy="140" r="3.5" />
        <circle cx="260" cy="138" r="3.5" />
        <circle cx="290" cy="140" r="3.5" />
        <circle cx="360" cy="138" r="3.5" />
      </g>

      <rect x="158" y="168" width="26" height="8" fill="none" stroke="#9a6b16" strokeWidth="1.2" />
      <rect x="356" y="168" width="26" height="8" fill="none" stroke="#9a6b16" strokeWidth="1.2" />
      <path d="M212 104h36M224 100l-6 4 6 4M236 108l6-4-6-4" stroke="#9a6b16" strokeWidth="1.2" fill="none" />

      <g fill="#7a837d" fontSize="10">
        <text x="4" y="86">Aire</text>
        <text x="4" y="99" fill="#a9b2ab">temperatura, humedad, CO2</text>
        <line x1="140" y1="95" x2="168" y2="112" stroke="#e4e8e4" />

        <text x="4" y="150">Equipos de clima</text>
        <text x="4" y="163" fill="#a9b2ab">calor, refrigeración y luz</text>
        <line x1="112" y1="159" x2="156" y2="170" stroke="#e4e8e4" />

        <text x="4" y="216">Sustrato</text>
        <text x="4" y="229" fill="#a9b2ab">agua, sales y pH</text>
        <line x1="96" y1="212" x2="150" y2="196" stroke="#e4e8e4" />

        <text x="404" y="86">Ventana</text>
        <text x="404" y="99" fill="#a9b2ab">renovación de aire</text>
        <line x1="322" y1="82" x2="400" y2="82" stroke="#e4e8e4" />

        <text x="404" y="150">Cultivo</text>
        <text x="404" y="163" fill="#a9b2ab">biomasa y transpiración</text>
        <line x1="368" y1="146" x2="400" y2="146" stroke="#e4e8e4" />
      </g>
    </svg>
  );
}
