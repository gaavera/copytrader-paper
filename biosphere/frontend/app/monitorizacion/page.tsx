"use client";

import { useState } from "react";

import { SensorTable } from "@/components/SensorTable";
import { VariableChart } from "@/components/VariableChart";
import { Badge, Cell, Failure, Loading, Row, Section, Table } from "@/components/primitives";
import { useSession } from "@/components/session";
import { SENSOR_STATUS } from "@/components/status";
import { dateTime, number } from "@/lib/format";

export default function Monitoring() {
  const { snapshot } = useSession();
  const [variable, setVariable] = useState("air_temperature");
  const { data, error, reload } = snapshot;

  if (error) return <Failure message={error} onRetry={reload} />;
  if (!data) return <Loading lines={8} />;

  const zone = data.greenhouse.timezone;
  const selected = data.sensors.find((sensor) => sensor.variable === variable) ?? data.sensors[0];

  return (
    <div className="space-y-8">
      <header>
        <h1 className="font-serif text-2xl">Monitorización</h1>
        <p className="mt-1 text-small text-muted">
          Lectura a lectura: estado del sensor, rango de trabajo del instrumento y rango recomendado para el
          cultivo. Elige una variable en la tabla para ver su histórico.
        </p>
      </header>

      <Section title="Lecturas actuales" description="Pulsa una variable para graficarla.">
        <SensorTable
          sensors={data.sensors}
          timezone={zone}
          detailed
          onSelect={setVariable}
          selected={variable}
        />
      </Section>

      <Section
        title={`Histórico: ${selected.label}`}
        description="Línea continua: medida simulada. Los huecos son lecturas descartadas por el control de calidad."
      >
        <VariableChart
          variable={selected.variable}
          label={selected.label}
          target={selected.target}
          timezone={zone}
          height={300}
        />
      </Section>

      <Section
        title="Instrumentación"
        description="Cada sensor declara su intervalo de muestreo y su rango de medida; fuera de él la lectura se marca como avería."
      >
        <Table head={["Sensor", "Ubicación", "Muestreo", "Rango del instrumento", "Última lectura", "Estado"]}>
          {data.sensors.map((sensor) => (
            <Row key={sensor.id}>
              <Cell align="left">
                <span className="font-mono text-micro">{sensor.id}</span>
                <span className="ml-2">{sensor.label}</span>
              </Cell>
              <Cell align="left" className="text-muted">
                {sensor.location}
              </Cell>
              <Cell className="tabular text-muted">{sensor.sampling_seconds} s</Cell>
              <Cell className="tabular text-muted">
                {number(sensor.operating_min, 0)} – {number(sensor.operating_max, 0)} {sensor.unit}
              </Cell>
              <Cell className="tabular text-muted">{dateTime(sensor.last_ts, zone)}</Cell>
              <Cell>
                <Badge tone={SENSOR_STATUS[sensor.status].tone}>{SENSOR_STATUS[sensor.status].label}</Badge>
              </Cell>
            </Row>
          ))}
        </Table>
      </Section>
    </div>
  );
}
