"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import { Button, Failure } from "@/components/primitives";

export default function SignIn() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/login", { username, password });
      // Recarga completa: así el contexto vuelve a leer la identidad desde la cookie recién puesta
      window.location.assign("/");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo iniciar sesión");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-dvh place-items-center px-4">
      <div className="w-full max-w-sm">
        <h1 className="font-serif text-2xl">BIOSPHERE</h1>
        <p className="mt-1 text-small text-muted">
          Control y análisis de un invernadero simulado. Necesitas una cuenta para entrar.
        </p>
        <form onSubmit={submit} className="mt-6 space-y-3 border-t border-line pt-5">
          <label className="block">
            <span className="label">Usuario</span>
            <input
              className="field mt-1 w-full"
              name="username"
              value={username}
              autoComplete="username"
              autoFocus
              required
              onChange={(event) => setUsername(event.target.value)}
            />
          </label>
          <label className="block">
            <span className="label">Contraseña</span>
            <input
              className="field mt-1 w-full"
              name="password"
              type="password"
              value={password}
              autoComplete="current-password"
              required
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>
          {error ? <Failure message={error} /> : null}
          <Button type="submit" variant="primary" disabled={busy}>
            {busy ? "Comprobando…" : "Entrar"}
          </Button>
        </form>
      </div>
    </main>
  );
}
