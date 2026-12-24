"use client";

import { number, signed, time } from "@/lib/format";
import type { SensorOut } from "@/lib/types";

import { Badge, Cell, Dot, Row, Table } from "./primitives";
import { SENSOR_STATUS } from "./status";

export function SensorTable({
  sensors,
  timezone,
  detailed = false,
  onSelect,
  selected,
}: {
  sensors: SensorOut[];
  timezone?: string;
  detailed?: boolean;
  onSelect?: (variable: string) => void;
  selected?: string;
}) {
  const head = ["Variable", "Valor", "Rango objetivo", "1 h", "Estado"];
  if (detailed) head.splice(1, 0, "Ubicación");
  return (
    <Table head={head}>
      {sensors.map((sensor) => {
        const status = SENSOR_STATUS[sensor.status];
        const active = selected === sensor.variable;
        return (
          <Row key={sensor.id}>
            <Cell align="left">
              {onSelect ? (
                <button
                  type="button"
                  onClick={() => onSelect(sensor.variable)}
                  className={`text-left transition-colors duration-150 hover:text-green ${active ? "text-green" : ""}`}
                >
                  {sensor.label}
                </button>
              ) : (
                sensor.label
              )}
              <span className="ml-2 text-micro text-muted">{sensor.unit}</span>
            </Cell>
            {detailed ? (
              <Cell align="left" className="text-muted">
                {sensor.location}
              </Cell>
            ) : null}
            <Cell className="tabular">
              {sensor.value === null ? (
                <span className="text-muted">sin dato</span>
              ) : (
                <span className={sensor.in_target === false ? "text-amber" : ""}>
                  {number(sensor.value, sensor.variable === "ph" || sensor.variable === "ec" ? 2 : 1)}
                </span>
              )}
            </Cell>
            <Cell className="tabular text-muted">
              {sensor.target ? `${number(sensor.target[0], 1)} – ${number(sensor.target[1], 1)}` : "—"}
            </Cell>
            <Cell className="tabular text-muted">{signed(sensor.change_1h, 1)}</Cell>
            <Cell>
              <span className="inline-flex items-center justify-end gap-2">
                {sensor.status === "ok" && sensor.in_target === false ? (
                  <Badge tone="amber">Fuera de rango</Badge>
                ) : (
                  <span className="text-muted">{status.label}</span>
                )}
                <Dot tone={status.tone} title={`Última lectura: ${time(sensor.last_ts, timezone)}`} />
              </span>
            </Cell>
          </Row>
        );
      })}
    </Table>
  );
}
