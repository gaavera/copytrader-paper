"use client";

import { useState } from "react";

import { ActivityFeed } from "@/components/ActivityFeed";
import { MODE_LABEL } from "@/components/Shell";
import {
  Badge,
  Button,
  Cell,
  Empty,
  Failure,
  Loading,
  Row,
  Section,
  Table,
} from "@/components/primitives";
import { useGreenhousePath, useSession } from "@/components/session";
import { api, useResource } from "@/lib/api";
import { dateTime, duration, number, percent } from "@/lib/format";
import type { CommandOut, ControlMode, ControlOut, ControlSettings } from "@/lib/types";

const MODE_HELP: Record<ControlMode, string> = {
  manual: "Los equipos se quedan donde los dejes. El supervisor de seguridad sigue vigilando.",
  assisted: "El controlador propone y tú decides. Nada se aplica sin aprobación.",
  automatic: "El controlador decide cada pocos segundos. No se admiten órdenes manuales.",
};

const SUBSYSTEMS: { key: keyof ControlSettings; label: string }[] = [
  { key: "heating_enabled", label: "Calefacción" },
  { key: "ventilation_enabled", label: "Ventilación" },
  { key: "cooling_enabled", label: "Refrigeración" },
  { key: "irrigation_enabled", label: "Riego" },
  { key: "dosing_enabled", label: "Dosificación" },
  { key: "lighting_enabled", label: "Iluminación" },
];

export default function Automation() {
  const { snapshot, canOperate } = useSession();
  const controlPath = useGreenhousePath("/control");
  const control = useResource<ControlOut>(controlPath, 15_000);
  const proposalsPath = useGreenhousePath("/commands?status=proposed&limit=20");
  const proposals = useResource<CommandOut[]>(proposalsPath, 10_000);
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<{ id: string; label: string; level: number } | null>(null);

  const data = snapshot.data;
  const settings = control.data?.settings;

  async function act(key: string, action: () => Promise<unknown>) {
    setBusy(key);
    setProblem(null);
    try {
      await action();
      control.reload();
      proposals.reload();
      snapshot.reload();
    } catch (caught) {
      setProblem(caught instanceof Error ? caught.message : "No se pudo completar la acción");
    } finally {
      setBusy(null);
    }
  }

  const setMode = (mode: ControlMode) =>
    act(`mode-${mode}`, () => api.put(`${controlPath}/mode`, { mode }));

  const setSetting = (patch: Partial<ControlSettings>) =>
    settings && act("settings", () => api.put(`${controlPath}/settings`, { ...settings, ...patch }));

  const command = (actuator_id: string, level: number) =>
    act(`cmd-${actuator_id}`, () =>
      api.post("/commands", { actuator_id, level, reason: "Orden manual desde la interfaz" }),
    );

  if (snapshot.error) return <Failure message={snapshot.error} onRetry={snapshot.reload} />;
  if (!data || !control.data) return <Loading lines={8} />;

  const zone = data.greenhouse.timezone;
  const manual = data.greenhouse.control_mode === "manual";

  return (
    <div className="space-y-8">
      <header>
        <h1 className="font-serif text-2xl">Automatización</h1>
        <p className="mt-1 text-small text-muted">
          El motor de control es quien actúa; esta pantalla solo encarga órdenes. Toda orden pasa por el
          supervisor de seguridad, que puede limitarla o rechazarla.
        </p>
      </header>

      {problem ? <Failure message={problem} /> : null}

      <Section title="Modo de control" description={MODE_HELP[data.greenhouse.control_mode]}>
        <div className="flex flex-wrap gap-2">
          {(["manual", "assisted", "automatic"] as ControlMode[]).map((mode) => (
            <Button
              key={mode}
              variant={data.greenhouse.control_mode === mode ? "primary" : "secondary"}
              disabled={!canOperate || busy !== null}
              onClick={() => void setMode(mode)}
            >
              {MODE_LABEL[mode]}
            </Button>
          ))}
        </div>
        {!canOperate ? (
          <p className="mt-3 text-small text-muted">Tu rol solo permite consultar.</p>
        ) : null}
      </Section>

      <Section
        title="Equipos"
        description="Nivel actual, consumo instantáneo y límites aplicados por seguridad."
      >
        <Table head={["Equipo", "Ubicación", "Nivel", "Potencia", "Hoy", "Acción"]}>
          {data.actuators.map((actuator) => (
            <Row key={actuator.id} muted={!actuator.enabled}>
              <Cell align="left">
                {actuator.label}
                {/* Todas las notas, no solo la primera. El supervisor encadena límites y el que
                    manda suele ser el último: con 45 °C y una racha de 18 m/s apunta «ventilación
                    forzada» y «viento superior a 15 m/s», y enseñando solo la primera el operador
                    lee que la ventilación está forzada mientras ve la ventana al 10 %. */}
                {actuator.notes.map((note) => (
                  <span key={note} className="ml-2">
                    <Badge tone="amber">{note}</Badge>
                  </span>
                ))}
                {!actuator.enabled ? <span className="ml-2 text-micro">desactivado</span> : null}
              </Cell>
              <Cell align="left" className="text-muted">
                {actuator.location}
              </Cell>
              <Cell className="tabular">{percent(actuator.level, 0)}</Cell>
              <Cell className="tabular text-muted">{number(actuator.power_w, 0)} W</Cell>
              <Cell className="tabular text-muted">{duration(actuator.hours_today)}</Cell>
              <Cell>
                {manual && canOperate ? (
                  actuator.modulating ? (
                    <input
                      type="range"
                      min={0}
                      max={100}
                      step={5}
                      defaultValue={Math.round(actuator.level * 100)}
                      disabled={!actuator.enabled || busy !== null}
                      aria-label={`Nivel de ${actuator.label}`}
                      className="w-28 accent-[#386b52]"
                      onMouseUp={(event) =>
                        void command(actuator.id, Number((event.target as HTMLInputElement).value) / 100)
                      }
                      onTouchEnd={(event) =>
                        void command(actuator.id, Number((event.target as HTMLInputElement).value) / 100)
                      }
                    />
                  ) : (
                    <Button
                      variant="secondary"
                      disabled={!actuator.enabled || busy !== null}
                      onClick={() =>
                        setConfirming({
                          id: actuator.id,
                          label: actuator.label,
                          level: actuator.level > 0 ? 0 : 1,
                        })
                      }
                    >
                      {actuator.level > 0 ? "Apagar" : "Encender"}
                    </Button>
                  )
                ) : (
                  <span className="text-micro text-muted">
                    {manual ? "solo lectura" : "lo decide el controlador"}
                  </span>
                )}
              </Cell>
            </Row>
          ))}
        </Table>
        <p className="mt-2 text-micro text-muted">
          Las órdenes manuales solo se admiten en modo manual. El motor las ejecuta en el siguiente ciclo, de
          unos cinco segundos.
        </p>
      </Section>

      {confirming ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Confirmar acción"
          className="fixed inset-0 z-20 grid place-items-center bg-ink/20 px-4"
          onClick={() => setConfirming(null)}
        >
          <div
            className="w-full max-w-sm rounded-md border border-line bg-surface p-5"
            onClick={(event) => event.stopPropagation()}
          >
            <h3 className="font-serif text-lg">
              {confirming.level > 0 ? "Encender" : "Apagar"} {confirming.label.toLowerCase()}
            </h3>
            <p className="mt-2 text-small text-muted">
              La orden queda registrada con tu usuario. El supervisor de seguridad puede modificarla si
              incumple un límite o un interbloqueo.
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <Button variant="quiet" onClick={() => setConfirming(null)}>
                Cancelar
              </Button>
              <Button
                variant="primary"
                onClick={() => {
                  void command(confirming.id, confirming.level);
                  setConfirming(null);
                }}
              >
                Confirmar
              </Button>
            </div>
          </div>
        </div>
      ) : null}

      <Section
        title="Propuestas pendientes"
        description="En modo asistido el controlador propone y la orden espera tu aprobación hasta que caduca."
      >
        {proposals.data?.length ? (
          <Table head={["Equipo", "Nivel propuesto", "Motivo", "Caduca", "Decisión"]}>
            {proposals.data.map((proposal) => (
              <Row key={proposal.id}>
                <Cell align="left">{proposal.label}</Cell>
                <Cell className="tabular">{percent(proposal.requested_level, 0)}</Cell>
                <Cell align="left" className="text-muted">
                  {proposal.reason}
                </Cell>
                <Cell className="tabular text-muted">{dateTime(proposal.expires_at, zone)}</Cell>
                <Cell>
                  <span className="flex justify-end gap-2">
                    <Button
                      variant="primary"
                      disabled={!canOperate || busy !== null}
                      onClick={() => void act(`ok-${proposal.id}`, () => api.post(`/commands/${proposal.id}/approve`))}
                    >
                      Aprobar
                    </Button>
                    <Button
                      disabled={!canOperate || busy !== null}
                      onClick={() => void act(`no-${proposal.id}`, () => api.post(`/commands/${proposal.id}/reject`))}
                    >
                      Rechazar
                    </Button>
                  </span>
                </Cell>
              </Row>
            ))}
          </Table>
        ) : (
          <Empty>
            {data.greenhouse.control_mode === "assisted"
              ? "El controlador no propone cambios ahora mismo."
              : "Solo hay propuestas en modo asistido."}
          </Empty>
        )}
      </Section>

      <Section
        title="Reglas de control"
        description="Ajustes del usuario sobre las consignas del cultivo. Los límites de seguridad no se pueden tocar aquí."
      >
        <div className="grid gap-8 lg:grid-cols-2">
          <div>
            <p className="label mb-2">Subsistemas</p>
            <ul className="space-y-1.5">
              {SUBSYSTEMS.map((item) => (
                <li key={item.key} className="flex items-center justify-between text-small">
                  <label htmlFor={item.key} className="cursor-pointer">
                    {item.label}
                  </label>
                  <input
                    id={item.key}
                    type="checkbox"
                    className="size-4 accent-[#386b52]"
                    checked={Boolean(settings?.[item.key])}
                    disabled={!canOperate || busy !== null}
                    onChange={(event) => void setSetting({ [item.key]: event.target.checked })}
                  />
                </li>
              ))}
            </ul>
          </div>
          <div className="space-y-4">
            <Slider
              label="Corrección de la consigna de calefacción"
              unit="°C"
              min={-3}
              max={3}
              step={0.5}
              value={settings?.heating_offset ?? 0}
              disabled={!canOperate}
              onCommit={(value) => void setSetting({ heating_offset: value })}
            />
            <Slider
              label="Corrección de la consigna de ventilación"
              unit="°C"
              min={-3}
              max={3}
              step={0.5}
              value={settings?.ventilation_offset ?? 0}
              disabled={!canOperate}
              onCommit={(value) => void setSetting({ ventilation_offset: value })}
            />
            <Slider
              label="Agotamiento permitido antes de regar"
              unit="% del agua fácilmente disponible"
              min={0.2}
              max={0.8}
              step={0.05}
              digits={2}
              value={settings?.irrigation_depletion ?? 0.5}
              disabled={!canOperate}
              onCommit={(value) => void setSetting({ irrigation_depletion: value })}
            />
          </div>
        </div>
        {control.data ? (
          <dl className="mt-6 grid gap-x-6 gap-y-1 border-t border-line pt-4 text-small sm:grid-cols-2 lg:grid-cols-4">
            <Consigna label="Calefacción día/noche" value={`${number(control.data.setpoints.heating_day, 1)} / ${number(control.data.setpoints.heating_night, 1)} °C`} />
            <Consigna label="Ventilación día/noche" value={`${number(control.data.setpoints.ventilation_day, 1)} / ${number(control.data.setpoints.ventilation_night, 1)} °C`} />
            <Consigna label="Riego" value={`${number(control.data.setpoints.moisture_start, 1)} → ${number(control.data.setpoints.moisture_stop, 1)} %`} />
            <Consigna label="Luz diaria objetivo" value={`${number(control.data.setpoints.dli, 0)} mol/m²`} />
          </dl>
        ) : null}
      </Section>

      <Section title="Historial de actuación" description="Qué hizo el sistema y por qué.">
        <ActivityFeed limit={25} timezone={zone} />
      </Section>
    </div>
  );
}

function Consigna({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="label">{label}</dt>
      <dd className="tabular">{value}</dd>
    </div>
  );
}

function Slider({
  label,
  unit,
  min,
  max,
  step,
  value,
  digits = 1,
  disabled,
  onCommit,
}: {
  label: string;
  unit: string;
  min: number;
  max: number;
  step: number;
  value: number;
  digits?: number;
  disabled?: boolean;
  onCommit: (value: number) => void;
}) {
  const [local, setLocal] = useState(value);
  return (
    <label className="block">
      <span className="flex items-baseline justify-between">
        <span className="label">{label}</span>
        <span className="tabular text-small">
          {number(local, digits)} <span className="text-muted">{unit}</span>
        </span>
      </span>
      <input
        type="range"
        className="mt-1 w-full accent-[#386b52]"
        min={min}
        max={max}
        step={step}
        value={local}
        disabled={disabled}
        onChange={(event) => setLocal(Number(event.target.value))}
        onMouseUp={() => onCommit(local)}
        onTouchEnd={() => onCommit(local)}
        onKeyUp={() => onCommit(local)}
      />
    </label>
  );
}
