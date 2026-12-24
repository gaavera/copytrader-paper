"use client";

import type { ReactNode } from "react";

/** Bloques de composición: secciones con regla superior, no tarjetas por todo. */
export function Section({
  title,
  description,
  aside,
  children,
  as = "section",
}: {
  title: string;
  description?: string;
  aside?: ReactNode;
  children: ReactNode;
  as?: "section" | "div";
}) {
  const Tag = as;
  return (
    <Tag className="border-t border-line pt-4">
      <header className="mb-4 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <div>
          <h2 className="font-serif text-lg leading-tight">{title}</h2>
          {description ? <p className="mt-1 max-w-prose text-small text-muted">{description}</p> : null}
        </div>
        {aside ? <div className="flex items-center gap-3 text-small text-muted">{aside}</div> : null}
      </header>
      {children}
    </Tag>
  );
}

const TONES = {
  neutral: "bg-canvas text-muted",
  green: "bg-green-soft text-green",
  amber: "bg-amber-soft text-amber",
  red: "bg-red-soft text-red",
} as const;

export type Tone = keyof typeof TONES;

export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center rounded-xs px-1.5 py-0.5 text-micro ${TONES[tone]}`}>
      {children}
    </span>
  );
}

const DOTS: Record<Tone, string> = {
  neutral: "bg-line-strong",
  green: "bg-green",
  amber: "bg-amber",
  red: "bg-red",
};

export function Dot({ tone, title }: { tone: Tone; title?: string }) {
  return (
    <span
      title={title}
      aria-label={title}
      className={`inline-block size-2 shrink-0 rounded-full ${DOTS[tone]}`}
    />
  );
}

export function Button({
  children,
  onClick,
  variant = "secondary",
  disabled,
  type = "button",
  title,
}: {
  children: ReactNode;
  onClick?: () => void;
  variant?: "primary" | "secondary" | "quiet";
  disabled?: boolean;
  type?: "button" | "submit";
  title?: string;
}) {
  const styles = {
    primary: "bg-green text-white hover:bg-[#2d5742]",
    secondary: "border border-line-strong bg-surface hover:bg-canvas",
    quiet: "text-muted hover:text-ink",
  }[variant];
  return (
    <button
      type={type}
      title={title}
      onClick={onClick}
      disabled={disabled}
      className={`rounded-sm px-2.5 py-1 text-small transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-45 ${styles}`}
    >
      {children}
    </button>
  );
}

export function Table({ head, children }: { head: ReactNode[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[34rem] border-collapse text-small">
        <thead>
          <tr className="border-b border-line">
            {head.map((cell, index) => (
              <th
                key={index}
                scope="col"
                className={`label pb-2 pl-4 font-normal first:pl-0 ${index === 0 ? "text-left" : "text-right"}`}
              >
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function Row({ children, muted }: { children: ReactNode; muted?: boolean }) {
  return (
    <tr className={`border-b border-line/70 last:border-0 ${muted ? "text-muted" : ""}`}>{children}</tr>
  );
}

export function Cell({
  children,
  align = "right",
  className = "",
}: {
  children: ReactNode;
  align?: "left" | "right";
  className?: string;
}) {
  return (
    <td className={`py-2 pl-4 first:pl-0 ${align === "left" ? "text-left" : "text-right"} ${className}`}>
      {children}
    </td>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-6 text-small text-muted">{children}</p>;
}

export function Loading({ lines = 3 }: { lines?: number }) {
  return (
    <div aria-busy="true" className="space-y-2 py-2">
      {Array.from({ length: lines }).map((_, index) => (
        <div key={index} className="h-4 animate-pulse rounded-xs bg-line/70" style={{ width: `${90 - index * 12}%` }} />
      ))}
    </div>
  );
}

export function Failure({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-3 border-l-2 border-red bg-red-soft/60 px-3 py-2 text-small">
      <span>{message}</span>
      {onRetry ? <Button onClick={onRetry} variant="quiet">Reintentar</Button> : null}
    </div>
  );
}

export function Figure({
  label,
  value,
  unit,
  note,
}: {
  label: string;
  value: ReactNode;
  unit?: string;
  note?: ReactNode;
}) {
  return (
    <div>
      <p className="label">{label}</p>
      <p className="tabular mt-1 text-xl leading-tight">
        {value}
        {unit ? <span className="ml-1 text-small text-muted">{unit}</span> : null}
      </p>
      {note ? <p className="mt-0.5 text-micro text-muted">{note}</p> : null}
    </div>
  );
}
