"use client";

import { Chart } from "@/components/Chart";
import { Cell, Failure, Figure, Loading, Row, Section, Table } from "@/components/primitives";
import { useGreenhousePath, useSession } from "@/components/session";
import { useResource } from "@/lib/api";
import { number } from "@/lib/format";
import type { UsageDay } from "@/lib/types";

const EQUIPMENT: Record<string, string> = {
  irrigation: "Riego",
  fan: "Ventiladores",
  heating: "Calefacción",
  cooling: "Refrigeración",
  lighting: "Iluminación",
  nutrient_dosing: "Dosificación de nutrientes",
  ph_dosing: "Dosificación de ácido",
  window: "Ventanas",
};

export default function Resources() {
  const { snapshot } = useSession();
  const usage = useResource<UsageDay[]>(useGreenhousePath("/usage?days=14"), 60_000);
  const area = snapshot.data?.greenhouse.floor_area_m2 ?? 1;

  if (usage.error) return <Failure message={usage.error} onRetry={usage.reload} />;
  if (!usage.data) return <Loading lines={8} />;

  const days = usage.data;
  const total = days.reduce(
    (sum, item) => ({
      water: sum.water + item.irrigation_l + item.cooling_l,
      drainage: sum.drainage + item.drainage_l,
      electricity: sum.electricity + Object.values(item.electricity_kwh).reduce((a, b) => a + b, 0),
      heat: sum.heat + item.heat_kwh,
      fertiliser: sum.fertiliser + item.fertiliser_g,
      cost: sum.cost + item.cost,
    }),
    { water: 0, drainage: 0, electricity: 0, heat: 0, fertiliser: 0, cost: 0 },
  );
  const byEquipment = Object.keys(EQUIPMENT)
    .map((key) => ({
      key,
      kwh: days.reduce((sum, item) => sum + (item.electricity_kwh[key] ?? 0), 0),
    }))
    .sort((a, b) => b.kwh - a.kwh);
  const chart = days.map((item) => ({
    x: new Date(`${item.day}T12:00:00Z`).toLocaleDateString("es-ES", { day: "2-digit", month: "short" }),
    agua: item.irrigation_l + item.cooling_l,
    electricidad: Object.values(item.electricity_kwh).reduce((a, b) => a + b, 0),
    calor: item.heat_kwh,
  }));

  return (
    <div className="space-y-8">
      <header>
        <h1 className="font-serif text-2xl">Recursos</h1>
        <p className="mt-1 text-small text-muted">
          Consumos de los contadores virtuales del invernadero, acumulados por hora. El coste usa tarifas de
          referencia configurables en el gemelo; no es una factura.
        </p>
      </header>

      <Section title={`Últimos ${days.length} días`} description="Totales de toda la instalación.">
        <div className="grid gap-x-8 gap-y-5 sm:grid-cols-2 lg:grid-cols-5">
          <Figure label="Agua" value={number(total.water, 0)} unit="L" note={`${number(total.water / area, 1)} L/m²`} />
          <Figure label="Drenaje" value={number(total.drainage, 0)} unit="L" note="agua que sale del sustrato" />
          <Figure label="Electricidad" value={number(total.electricity, 1)} unit="kWh" />
          <Figure label="Calor" value={number(total.heat, 1)} unit="kWh" note="energía térmica aportada" />
          <Figure label="Coste estimado" value={number(total.cost, 2)} unit="€" />
        </div>
      </Section>

      <Section title="Evolución diaria" description="Agua en litros; energía en kWh, en el eje derecho.">
        <Chart
          data={chart}
          height={250}
          unit="L"
          rightUnit="kWh"
          series={[
            { key: "agua", name: "Agua", color: "#4a6b86" },
            { key: "electricidad", name: "Electricidad", color: "#386b52", axis: "right" },
            { key: "calor", name: "Calor", color: "#9a6b16", axis: "right" },
          ]}
        />
      </Section>

      <Section title="Electricidad por equipo" description="Dónde se va el consumo eléctrico del periodo.">
        <Table head={["Equipo", "Consumo", "Parte del total"]}>
          {byEquipment.map((item) => (
            <Row key={item.key} muted={item.kwh === 0}>
              <Cell align="left">{EQUIPMENT[item.key]}</Cell>
              <Cell className="tabular">{number(item.kwh, 2)} kWh</Cell>
              <Cell className="tabular text-muted">
                {total.electricity > 0 ? `${number((100 * item.kwh) / total.electricity, 1)} %` : "—"}
              </Cell>
            </Row>
          ))}
        </Table>
      </Section>

      <Section title="Detalle por día" description="Cada fila agrupa las horas registradas por el motor.">
        <Table head={["Día", "Riego", "Refrigeración", "Drenaje", "Calor", "Fertilizante", "Coste"]}>
          {[...days].reverse().map((item) => (
            <Row key={item.day}>
              <Cell align="left" className="tabular">
                {new Date(`${item.day}T12:00:00Z`).toLocaleDateString("es-ES", {
                  weekday: "short",
                  day: "2-digit",
                  month: "short",
                })}
              </Cell>
              <Cell className="tabular">{number(item.irrigation_l, 0)} L</Cell>
              <Cell className="tabular">{number(item.cooling_l, 0)} L</Cell>
              <Cell className="tabular text-muted">{number(item.drainage_l, 0)} L</Cell>
              <Cell className="tabular">{number(item.heat_kwh, 1)} kWh</Cell>
              <Cell className="tabular">{number(item.fertiliser_g, 0)} g</Cell>
              <Cell className="tabular">{number(item.cost, 2)} €</Cell>
            </Row>
          ))}
        </Table>
      </Section>
    </div>
  );
}
