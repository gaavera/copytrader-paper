"use client";

import { useState } from "react";

import { Badge, Button, Cell, Failure, Loading, Row, Section, Table } from "@/components/primitives";
import { useGreenhousePath, useSession } from "@/components/session";
import { api, useResource } from "@/lib/api";
import { day, number } from "@/lib/format";
import type { CropSummary, CycleOut } from "@/lib/types";

interface Range {
  min: number;
  max: number;
  unit: string;
  source: string;
  note?: string | null;
}

interface CropProfile {
  slug: string;
  name: string;
  scientific_name: string;
  version: number;
  climate: Record<string, Range>;
  root_zone: Record<string, Range>;
  growth: Record<string, Range>;
}

export default function Crops() {
  const { snapshot, canOperate } = useSession();
  const cyclesPath = useGreenhousePath("/cycles");
  const cycles = useResource<CycleOut[]>(cyclesPath, 30_000);
  const crops = useResource<CropSummary[]>("/crops", 0);
  const [slug, setSlug] = useState<string>("");
  const profileSlug = slug || snapshot.data?.cycle.slug || "";
  const profile = useResource<CropProfile>(profileSlug ? `/crops/${profileSlug}` : null, 0);
  // El mismo rango que valida la API. Comprobarlo aquí no sustituye a la validación del servidor:
  // la evita, que no es lo mismo. Sin esto el usuario recibía el mensaje de Pydantic, en inglés y
  // con el nombre interno del campo, en una aplicación que está entera en español.
  const [density, setDensity] = useState(2.5);
  const densityValid = Number.isFinite(density) && density > 0 && density <= 60;
  const [harvest, setHarvest] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const active = cycles.data?.find((cycle) => cycle.ended_on === null);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      cycles.reload();
      snapshot.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo completar la acción");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-8">
      <header>
        <h1 className="font-serif text-2xl">Cultivos</h1>
        <p className="mt-1 text-small text-muted">
          Ciclos del invernadero y parámetros agronómicos. Cada valor indica su fuente; los marcados como
          demostración no deben usarse para decidir en una instalación real.
        </p>
      </header>

      {error ? <Failure message={error} /> : null}

      <Section title="Ciclo activo" description="Al cerrar un ciclo puedes anotar la cosecha realmente pesada.">
        {active ? (
          <div className="flex flex-wrap items-end gap-6">
            <div>
              <p className="label">Cultivo</p>
              <p className="text-lg">{active.crop}</p>
              <p className="text-small text-muted">
                Plantado el {day(active.planted_on)} · día {active.day} · {number(active.plants_per_m2, 1)}{" "}
                plantas/m²
              </p>
            </div>
            {canOperate ? (
              <label className="block">
                <span className="label">Cosecha medida (kg/m²)</span>
                <input
                  className="field mt-1 w-40"
                  inputMode="decimal"
                  value={harvest}
                  placeholder="opcional"
                  onChange={(event) => setHarvest(event.target.value.replace(",", "."))}
                />
              </label>
            ) : null}
            {canOperate ? (
              <Button
                variant="secondary"
                disabled={busy}
                onClick={() =>
                  void run(() =>
                    api.post(`${cyclesPath}/close`, {
                      measured_yield_kg_m2: harvest === "" ? null : Number(harvest),
                    }),
                  )
                }
              >
                Cerrar ciclo
              </Button>
            ) : null}
          </div>
        ) : (
          <div className="flex flex-wrap items-end gap-4">
            <p className="text-small text-muted">No hay ningún ciclo activo.</p>
            {canOperate ? (
              <>
                <label className="block">
                  <span className="label">Cultivo</span>
                  <select
                    className="field mt-1 block"
                    value={profileSlug}
                    onChange={(event) => setSlug(event.target.value)}
                  >
                    {(crops.data ?? []).map((crop) => (
                      <option key={crop.slug} value={crop.slug}>
                        {crop.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block">
                  <span className="label">Plantas por m²</span>
                  <input
                    className="field mt-1 w-28"
                    name="plants_per_m2"
                    inputMode="decimal"
                    aria-invalid={!densityValid}
                    value={density}
                    onChange={(event) => setDensity(Number(event.target.value.replace(",", ".")) || 0)}
                  />
                  {!densityValid ? (
                    <span className="mt-1 block text-micro text-muted">Entre 0 y 60 plantas por m²</span>
                  ) : null}
                </label>
                <Button
                  variant="primary"
                  disabled={busy || !profileSlug || !densityValid}
                  onClick={() =>
                    void run(() =>
                      api.post(`${cyclesPath}`, { crop: profileSlug, plants_per_m2: density }),
                    )
                  }
                >
                  Iniciar ciclo
                </Button>
              </>
            ) : null}
          </div>
        )}
      </Section>

      <Section title="Historial de ciclos" description="La cosecha medida es un dato de entrada: solo existe si se anota.">
        {cycles.data?.length ? (
          <Table head={["Cultivo", "Plantación", "Cierre", "Días", "Plantas/m²", "Cosecha medida"]}>
            {cycles.data.map((cycle) => (
              <Row key={cycle.id} muted={cycle.ended_on !== null}>
                <Cell align="left">
                  {cycle.crop} {cycle.ended_on === null ? <Badge tone="green">activo</Badge> : null}
                </Cell>
                <Cell className="tabular text-muted">{day(cycle.planted_on)}</Cell>
                <Cell className="tabular text-muted">{cycle.ended_on ? day(cycle.ended_on) : "—"}</Cell>
                <Cell className="tabular">{cycle.day}</Cell>
                <Cell className="tabular">{number(cycle.plants_per_m2, 1)}</Cell>
                <Cell className="tabular">
                  {cycle.measured_yield_kg_m2 === null ? (
                    <span className="text-muted">sin anotar</span>
                  ) : (
                    `${number(cycle.measured_yield_kg_m2, 2)} kg/m²`
                  )}
                </Cell>
              </Row>
            ))}
          </Table>
        ) : (
          <Loading lines={3} />
        )}
      </Section>

      <Section
        title="Parámetros del cultivo"
        description="Rangos que usan el controlador y las alertas. Se publican con la referencia de la que salen."
        aside={
          <select className="field" value={profileSlug} onChange={(event) => setSlug(event.target.value)}>
            {(crops.data ?? []).map((crop) => (
              <option key={crop.slug} value={crop.slug}>
                {crop.name}
              </option>
            ))}
          </select>
        }
      >
        {profile.data ? (
          <>
            <p className="mb-3 text-small text-muted">
              <em>{profile.data.scientific_name}</em> · versión {profile.data.version} del perfil
            </p>
            <Table head={["Parámetro", "Mínimo", "Máximo", "Unidad", "Fuente"]}>
              {(["climate", "root_zone", "growth"] as const).flatMap((group) =>
                Object.entries(profile.data![group]).map(([key, range]) => (
                  <Row key={`${group}-${key}`}>
                    <Cell align="left">{PARAMETERS[key] ?? key}</Cell>
                    <Cell className="tabular">{number(range.min, 2)}</Cell>
                    <Cell className="tabular">{number(range.max, 2)}</Cell>
                    <Cell className="text-muted">{range.unit}</Cell>
                    <Cell className="text-muted">
                      {range.source === "DEMO" ? <Badge tone="amber">demostración</Badge> : range.source}
                    </Cell>
                  </Row>
                )),
              )}
            </Table>
          </>
        ) : (
          <Loading lines={6} />
        )}
      </Section>
    </div>
  );
}

const PARAMETERS: Record<string, string> = {
  temperature_day: "Temperatura de día",
  temperature_night: "Temperatura de noche",
  relative_humidity: "Humedad relativa",
  co2: "CO2",
  daily_light_integral: "Luz diaria integrada",
  ec: "Conductividad eléctrica",
  ph: "pH",
  substrate_moisture: "Humedad del sustrato",
  root_temperature: "Temperatura de la raíz",
  cycle_days: "Duración del ciclo",
  transplant_biomass: "Biomasa al trasplante",
  harvest_index: "Índice de cosecha",
  product_dry_matter: "Materia seca del producto",
  dry_matter_yield: "Rendimiento de materia seca",
  max_lai: "Índice de área foliar máximo",
  leaf_area: "Área foliar específica",
  depletion_fraction: "Fracción de agotamiento",
  respiration: "Respiración de mantenimiento",
};
