"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { ago, dateTime } from "@/lib/format";
import type { ControlMode } from "@/lib/types";

import { Badge, Dot } from "./primitives";
import { useSession } from "./session";

const SECTIONS = [
  { href: "/", label: "Resumen" },
  { href: "/monitorizacion", label: "Monitorización" },
  { href: "/automatizacion", label: "Automatización" },
  { href: "/inteligencia", label: "Inteligencia" },
  { href: "/gemelo", label: "Gemelo digital" },
  { href: "/cultivos", label: "Cultivos" },
  { href: "/recursos", label: "Recursos" },
  { href: "/analitica", label: "Analítica" },
  { href: "/dispositivos", label: "Dispositivos" },
  { href: "/ajustes", label: "Ajustes" },
];

export const MODE_LABEL: Record<ControlMode, string> = {
  manual: "Manual",
  assisted: "Asistido",
  automatic: "Automático",
};

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { identity, greenhouses, greenhouseId, selectGreenhouse, snapshot, signOut } = useSession();
  const [open, setOpen] = useState(false);

  if (pathname === "/entrar") return <>{children}</>;
  if (!identity) return null;

  const data = snapshot.data;
  const stale = data ? !data.online : false;
  const alerts = data?.alerts.length ?? 0;

  return (
    <div className="min-h-dvh bg-surface lg:grid lg:grid-cols-[13rem_1fr] lg:bg-[linear-gradient(to_right,#ffffff_13rem,var(--color-canvas)_13rem)]">
      <aside className="border-line bg-surface lg:sticky lg:top-0 lg:h-dvh lg:border-r">
        <div className="flex items-center justify-between border-b border-line px-4 py-3 lg:border-0">
          <Link href="/" className="font-serif text-base tracking-tight">
            BIOSPHERE
          </Link>
          <button
            type="button"
            className="text-small text-muted lg:hidden"
            aria-expanded={open}
            onClick={() => setOpen((value) => !value)}
          >
            {open ? "Cerrar" : "Menú"}
          </button>
        </div>
        <nav className={`px-2 pb-3 lg:block ${open ? "block" : "hidden"}`}>
          {SECTIONS.map((section) => {
            const active = pathname === section.href;
            return (
              <Link
                key={section.href}
                href={section.href}
                onClick={() => setOpen(false)}
                aria-current={active ? "page" : undefined}
                className={`flex items-center justify-between rounded-sm px-2 py-1.5 text-small transition-colors duration-150 ${
                  active ? "bg-green-soft text-green" : "text-muted hover:bg-canvas hover:text-ink"
                }`}
              >
                {section.label}
                {section.href === "/" && alerts > 0 ? <Badge tone="amber">{alerts}</Badge> : null}
              </Link>
            );
          })}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-10 bg-canvas flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-line bg-canvas/95 px-4 py-2.5 backdrop-blur md:px-8">
          <select
            aria-label="Instalación"
            className="field"
            value={greenhouseId ?? ""}
            onChange={(event) => selectGreenhouse(Number(event.target.value))}
          >
            {greenhouses.map((greenhouse) => (
              <option key={greenhouse.id} value={greenhouse.id}>
                {greenhouse.name} · {greenhouse.crop}
              </option>
            ))}
          </select>
          <div className="flex items-center gap-2 text-small">
            <Dot tone={stale ? "red" : "green"} />
            <span className={stale ? "text-red" : "text-muted"}>
              {stale ? "Motor sin responder" : "Motor en marcha"}
            </span>
          </div>
          {data ? (
            <span className="text-small text-muted">
              Modo {MODE_LABEL[data.greenhouse.control_mode].toLowerCase()}
            </span>
          ) : null}
          <span className="text-small text-muted" title={dateTime(data?.engine_ts)}>
            Datos {ago(data?.engine_ts, snapshot.updatedAt ?? Date.now())}
          </span>
          <Badge>Datos simulados</Badge>
          <div className="ml-auto flex items-center gap-3 text-small">
            <span className="text-muted">
              {identity.username} · {identity.role}
            </span>
            <button type="button" className="text-muted hover:text-ink" onClick={() => void signOut()}>
              Salir
            </button>
          </div>
        </header>
        <main className="min-w-0 flex-1 bg-canvas px-4 py-6 md:px-8">{children}</main>
        <footer className="border-t border-line bg-canvas px-4 py-3 text-micro text-muted md:px-8">
          Instalación simulada. Ninguna lectura procede de un sensor físico y ningún equipo real recibe
          órdenes. Las predicciones aparecen siempre con línea discontinua y nunca sustituyen a una medida.
        </footer>
      </div>
    </div>
  );
}
