"use client";

import { useState } from "react";

import { Badge, Button, Cell, Failure, Loading, Row, Section, Table } from "@/components/primitives";
import { useSession } from "@/components/session";
import { api, useResource } from "@/lib/api";
import { number } from "@/lib/format";
import type { Identity, Role } from "@/lib/types";

const ROLES: { value: Role; label: string; description: string }[] = [
  { value: "viewer", label: "Consulta", description: "Ve todo; no puede ordenar nada." },
  { value: "operator", label: "Operación", description: "Ordena, aprueba propuestas y gestiona ciclos." },
  { value: "admin", label: "Administración", description: "Además, gestiona usuarios y dispositivos." },
];

export default function Settings() {
  const { identity, isAdmin, snapshot, greenhouses } = useSession();
  const users = useResource<Identity[]>(isAdmin ? "/users" : null, 0);
  const [form, setForm] = useState({ username: "", password: "", role: "viewer" as Role });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      users.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo completar la acción");
    } finally {
      setBusy(false);
    }
  }

  const data = snapshot.data;

  return (
    <div className="space-y-8">
      <header>
        <h1 className="font-serif text-2xl">Ajustes</h1>
        <p className="mt-1 text-small text-muted">Cuenta, permisos e información de la instalación.</p>
      </header>

      {error ? <Failure message={error} /> : null}

      <Section title="Tu cuenta" description="La sesión caduca a las doce horas y la cookie no es accesible desde JavaScript.">
        <dl className="grid gap-x-8 gap-y-2 text-small sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <dt className="label">Usuario</dt>
            <dd>{identity?.username}</dd>
          </div>
          <div>
            <dt className="label">Rol</dt>
            <dd>{ROLES.find((role) => role.value === identity?.role)?.label}</dd>
          </div>
          <div>
            <dt className="label">Permisos</dt>
            <dd className="text-muted">{ROLES.find((role) => role.value === identity?.role)?.description}</dd>
          </div>
        </dl>
      </Section>

      <Section title="Instalaciones" description="Invernaderos que puedes consultar desde el selector de la cabecera.">
        <Table head={["Nombre", "Cultivo", "Superficie", "Zona horaria", "Dispositivos"]}>
          {greenhouses.map((greenhouse) => (
            <Row key={greenhouse.id}>
              <Cell align="left">{greenhouse.name}</Cell>
              <Cell align="left" className="text-muted">
                {greenhouse.crop}
              </Cell>
              <Cell className="tabular">{number(greenhouse.floor_area_m2, 0)} m²</Cell>
              <Cell className="text-muted">{greenhouse.timezone}</Cell>
              <Cell>
                <Badge tone="amber">{greenhouse.device_mode === "simulated" ? "Simulados" : greenhouse.device_mode}</Badge>
              </Cell>
            </Row>
          ))}
        </Table>
        {data ? (
          <p className="mt-3 text-micro text-muted">
            Modelo del invernadero en uso: {data.model_version}. Tiempo exterior:{" "}
            {data.weather?.provider ?? "sin datos"}.
          </p>
        ) : null}
      </Section>

      {isAdmin ? (
        <Section title="Usuarios" description="Las contraseñas se guardan derivadas con scrypt; nunca en claro.">
          {users.data ? (
            <Table head={["Usuario", "Rol", "Acción"]}>
              {users.data.map((user) => (
                <Row key={user.username}>
                  <Cell align="left">{user.username}</Cell>
                  <Cell align="left" className="text-muted">
                    {ROLES.find((role) => role.value === user.role)?.label}
                  </Cell>
                  <Cell>
                    <Button
                      variant="secondary"
                      disabled={busy || user.username === identity?.username}
                      onClick={() => void run(() => api.delete(`/users/${user.username}`))}
                    >
                      Eliminar
                    </Button>
                  </Cell>
                </Row>
              ))}
            </Table>
          ) : (
            <Loading lines={3} />
          )}

          <form
            className="mt-6 flex flex-wrap items-end gap-3 border-t border-line pt-4"
            onSubmit={(event) => {
              event.preventDefault();
              void run(async () => {
                await api.post("/users", form);
                setForm({ username: "", password: "", role: "viewer" });
              });
            }}
          >
            <label className="block">
              <span className="label">Usuario</span>
              <input
                className="field mt-1 block"
                required
                minLength={3}
                value={form.username}
                onChange={(event) => setForm({ ...form, username: event.target.value })}
              />
            </label>
            <label className="block">
              <span className="label">Contraseña</span>
              <input
                className="field mt-1 block"
                type="password"
                required
                minLength={10}
                value={form.password}
                onChange={(event) => setForm({ ...form, password: event.target.value })}
              />
            </label>
            <label className="block">
              <span className="label">Rol</span>
              <select
                className="field mt-1 block"
                value={form.role}
                onChange={(event) => setForm({ ...form, role: event.target.value as Role })}
              >
                {ROLES.map((role) => (
                  <option key={role.value} value={role.value}>
                    {role.label}
                  </option>
                ))}
              </select>
            </label>
            <Button type="submit" variant="primary" disabled={busy}>
              Crear usuario
            </Button>
          </form>
          <p className="mt-2 text-micro text-muted">Mínimo diez caracteres. No se pueden cambiar contraseñas ajenas desde aquí.</p>
        </Section>
      ) : null}

      <Section title="Límites conocidos" description="Lo que esta versión no hace, para no dar por hecho lo que no existe.">
        <ul className="space-y-1.5 text-small text-muted">
          <li>· Todos los datos proceden de un modelo. No hay ningún sensor ni equipo físico conectado.</li>
          <li>· El tiempo exterior es sintético y determinista, no un pronóstico meteorológico.</li>
          <li>· No hay modelos de aprendizaje automático entrenados: harían falta datos reales medidos.</li>
          <li>· Los parámetros de crecimiento del tomate y del pimiento se han adaptado de la lechuga.</li>
          <li>· El índice de riesgo de hongos no está calibrado y no diagnostica enfermedades.</li>
        </ul>
      </Section>
    </div>
  );
}
