"use client";

import Link from "next/link";

import { ActivityFeed } from "@/components/ActivityFeed";
import { Recommendations } from "@/components/Recommendations";
import { SensorTable } from "@/components/SensorTable";
import { VariableChart } from "@/components/VariableChart";
import { MODE_LABEL } from "@/components/Shell";
import { Badge, Dot, Empty, Failure, Figure, Loading, Section } from "@/components/primitives";
import { useSession } from "@/components/session";
import { SEVERITY } from "@/components/status";
import { dateTime, duration, number, percent } from "@/lib/format";

export default function Overview() {
  const { snapshot } = useSession();
  const { data, error, reload } = snapshot;

  if (error) return <Failure message={error} onRetry={reload} />;
  if (!data) return <Loading lines={8} />;

  const zone = data.greenhouse.timezone;
  const healthy = data.sensors.filter((sensor) => sensor.status === "ok").length;
  const running = data.actuators.filter((actuator) => actuator.level > 0);
  const temperature = data.sensors.find((sensor) => sensor.variable === "air_temperature");

  return (
    <div className="space-y-8">
      <header>
        <h1 className="font-serif text-2xl leading-tight">{data.greenhouse.name}</h1>
        <p className="mt-1 text-small text-muted">
          {data.cycle.crop} · día {data.cycle.day} de un ciclo de {number(data.cycle.expected_days[0], 0)} a{" "}
          {number(data.cycle.expected_days[1], 0)} días · {number(data.greenhouse.floor_area_m2, 0)} m² ·{" "}
          {number(data.cycle.plants_per_m2, 1)} plantas/m²
        </p>
      </header>

      <Section title="Estado general" description="Lo que hay que mirar antes que nada.">
        <div className="grid gap-x-8 gap-y-5 sm:grid-cols-2 lg:grid-cols-4">
          <Figure
            label="Automatización"
            value={MODE_LABEL[data.greenhouse.control_mode]}
            note={
              data.greenhouse.control_mode === "assisted"
                ? `${data.pending_approvals} propuesta(s) por aprobar`
                : data.greenhouse.control_mode === "manual"
                  ? "El controlador no actúa"
                  : "El controlador decide y el supervisor limita"
            }
          />
          <Figure
            label="Sensores correctos"
            value={`${healthy}/${data.sensors.length}`}
            note={data.online ? "Motor de control en marcha" : "Motor parado: datos antiguos"}
          />
          <Figure
            label="Equipos en marcha"
            value={running.length}
            note={running.length ? running.map((actuator) => actuator.label).join(", ") : "Todo parado"}
          />
          <Figure
            label="Alertas abiertas"
            value={data.alerts.length}
            note={data.alerts.length ? "Revisa la lista inferior" : "Ninguna condición fuera de rango"}
          />
        </div>
        {data.weather ? (
          <p className="mt-5 border-t border-line pt-3 text-small text-muted">
            Exterior simulado: {number(data.weather.temperature_c, 1)} °C,{" "}
            {number(data.weather.relative_humidity_pct, 0)} % de humedad,{" "}
            {number(data.weather.solar_radiation_w_m2, 0)} W/m² y viento de{" "}
            {number(data.weather.wind_speed_m_s, 1)} m/s. Déficit de presión de vapor interior:{" "}
            {number(data.vpd_kpa, 2)} kPa.
          </p>
        ) : null}
      </Section>

      <Section
        title="Condiciones medidas"
        description="Valores de los sensores frente al rango recomendado para el cultivo."
        aside={<Link href="/monitorizacion" className="hover:text-ink">Ver detalle</Link>}
      >
        <SensorTable sensors={data.sensors} timezone={zone} />
      </Section>

      <Section title="Evolución" description="Medidas agregadas; el intervalo se elige en cada gráfica.">
        <div className="grid gap-8 xl:grid-cols-2">
          <VariableChart
            variable="air_temperature"
            label="Temperatura ambiental"
            target={temperature?.target ?? null}
            timezone={zone}
          />
          <VariableChart variable="relative_humidity" label="Humedad relativa" timezone={zone} />
        </div>
      </Section>

      <Section title="Alertas" description="Se abren solas cuando una condición persiste y se cierran al corregirse.">
        {data.alerts.length === 0 ? (
          <Empty>Sin alertas abiertas.</Empty>
        ) : (
          <ul className="divide-y divide-line/70">
            {data.alerts.map((alert) => (
              <li key={alert.id} className="flex items-baseline gap-3 py-2">
                <Dot tone={SEVERITY[alert.severity].tone} />
                <span className="flex-1 text-small">{alert.message}</span>
                {alert.acknowledged_by ? <Badge>Vista por {alert.acknowledged_by}</Badge> : null}
                <time className="tabular text-micro text-muted">{dateTime(alert.opened_at, zone)}</time>
              </li>
            ))}
          </ul>
        )}
      </Section>

      <div className="grid gap-8 xl:grid-cols-2">
        <Section title="Actividad del sistema" description="Riegos, ventilación, dosificación y avisos.">
          <ActivityFeed timezone={zone} />
        </Section>
        <Section
          title="Recomendaciones"
          description="Cada una explica el problema, la prueba en la que se basa y qué hacer."
          aside={<Link href="/inteligencia" className="hover:text-ink">Ver todas</Link>}
        >
          <Recommendations compact />
        </Section>
      </div>

      <Section title="Consumo de hoy" description="Contadores virtuales del invernadero.">
        <div className="grid gap-x-8 gap-y-5 sm:grid-cols-2 lg:grid-cols-4">
          <Figure
            label="Horas de riego"
            value={duration(
              data.actuators.find((actuator) => actuator.type === "irrigation")?.hours_today ?? 0,
            )}
          />
          <Figure
            label="Horas de calefacción"
            value={duration(data.actuators.find((actuator) => actuator.type === "heating")?.hours_today ?? 0)}
          />
          <Figure label="Biomasa estimada" value={number(data.estimates.biomass, 0)} unit="g MS/m²" note="Modelo, no medida" />
          <Figure
            label="Estrés hídrico"
            value={percent(data.estimates.water_stress ?? 0, 0)}
            note="0 % sin estrés"
          />
        </div>
      </Section>
    </div>
  );
}
