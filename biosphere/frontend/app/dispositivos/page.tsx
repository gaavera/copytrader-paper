"use client";

import { useState } from "react";

import { Badge, Button, Cell, Failure, Loading, Row, Section, Table } from "@/components/primitives";
import { useSession } from "@/components/session";
import { SENSOR_STATUS } from "@/components/status";
import { api, useResource } from "@/lib/api";
import { dateTime, number, percent } from "@/lib/format";
import type { VariableOut } from "@/lib/types";

export default function Devices() {
  const { snapshot, isAdmin } = useSession();
  const variables = useResource<VariableOut[]>("/catalog/variables", 0);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const data = snapshot.data;

  async function toggle(kind: "sensors" | "actuators", id: string, enabled: boolean) {
    setBusy(id);
    setError(null);
    try {
      await api.patch(`/${kind}/${id}`, { enabled });
      snapshot.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo cambiar el dispositivo");
    } finally {
      setBusy(null);
    }
  }

  if (snapshot.error) return <Failure message={snapshot.error} onRetry={snapshot.reload} />;
  if (!data) return <Loading lines={8} />;

  const zone = data.greenhouse.timezone;

  return (
    <div className="space-y-8">
      <header>
        <h1 className="font-serif text-2xl">Dispositivos</h1>
        <p className="mt-1 text-small text-muted">
          Inventario de la instalación. Todos los dispositivos son simulados: el modo físico está bloqueado en
          el arranque y la aplicación se niega a funcionar con él.
        </p>
      </header>

      {error ? <Failure message={error} /> : null}

      <Section title="Sensores" description="Desactivar un sensor deja su lazo de control sin lectura, y el supervisor lo lleva a posición segura.">
        <Table head={["Identificador", "Variable", "Ubicación", "Última lectura", "Estado", "Activo"]}>
          {data.sensors.map((sensor) => (
            <Row key={sensor.id} muted={!sensor.enabled}>
              <Cell align="left" className="font-mono text-micro">
                {sensor.id}
              </Cell>
              <Cell align="left">{sensor.label}</Cell>
              <Cell align="left" className="text-muted">
                {sensor.location}
              </Cell>
              <Cell className="tabular text-muted">{dateTime(sensor.last_ts, zone)}</Cell>
              <Cell>
                <Badge tone={SENSOR_STATUS[sensor.status].tone}>{SENSOR_STATUS[sensor.status].label}</Badge>
              </Cell>
              <Cell>
                <Button
                  variant="secondary"
                  disabled={!isAdmin || busy !== null}
                  onClick={() => void toggle("sensors", sensor.id, !sensor.enabled)}
                >
                  {sensor.enabled ? "Desactivar" : "Activar"}
                </Button>
              </Cell>
            </Row>
          ))}
        </Table>
      </Section>

      <Section title="Actuadores" description="Un actuador desactivado se fuerza a cero en cada ciclo del motor.">
        <Table head={["Identificador", "Equipo", "Potencia nominal", "Nivel", "Tipo", "Activo"]}>
          {data.actuators.map((actuator) => (
            <Row key={actuator.id} muted={!actuator.enabled}>
              <Cell align="left" className="font-mono text-micro">
                {actuator.id}
              </Cell>
              <Cell align="left">{actuator.label}</Cell>
              <Cell className="tabular text-muted">{number(actuator.rated_power_w, 0)} W</Cell>
              <Cell className="tabular">{percent(actuator.level, 0)}</Cell>
              <Cell className="text-muted">{actuator.modulating ? "Modulante" : "Todo o nada"}</Cell>
              <Cell>
                <Button
                  variant="secondary"
                  disabled={!isAdmin || busy !== null}
                  onClick={() => void toggle("actuators", actuator.id, !actuator.enabled)}
                >
                  {actuator.enabled ? "Desactivar" : "Activar"}
                </Button>
              </Cell>
            </Row>
          ))}
        </Table>
        {!isAdmin ? <p className="mt-3 text-small text-muted">Solo un administrador puede activar o desactivar equipos.</p> : null}
      </Section>

      <Section title="Catálogo de instrumentación" description="Rango de medida e intervalo de muestreo por variable.">
        {variables.data ? (
          <Table head={["Variable", "Unidad", "Rango", "Muestreo"]}>
            {variables.data.map((variable) => (
              <Row key={variable.id}>
                <Cell align="left">{variable.label}</Cell>
                <Cell className="text-muted">{variable.unit}</Cell>
                <Cell className="tabular text-muted">
                  {number(variable.minimum, 0)} – {number(variable.maximum, 0)}
                </Cell>
                <Cell className="tabular text-muted">{variable.sampling_seconds} s</Cell>
              </Row>
            ))}
          </Table>
        ) : (
          <Loading lines={4} />
        )}
      </Section>
    </div>
  );
}
