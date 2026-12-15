import type { ReactNode } from "react";

type Props = {
  id: string;
  title: string;
  subtitle?: string;
  accent?: "cyan" | "warn" | "danger" | "ok";
  live?: boolean;
  children: ReactNode;
};

const accentClass: Record<NonNullable<Props["accent"]>, string> = {
  cyan: "text-panel-accent border-panel-accent/40",
  warn: "text-panel-warn border-panel-warn/40",
  danger: "text-panel-danger border-panel-danger/40",
  ok: "text-panel-ok border-panel-ok/40",
};

export function PanelFrame({
  id,
  title,
  subtitle,
  accent = "cyan",
  live = false,
  children,
}: Props) {
  return (
    <section
      data-panel-id={id}
      className={`relative flex flex-col bg-panel-bg border rounded-lg overflow-hidden ${accentClass[accent]}`}
    >
      <header className="flex items-center justify-between px-6 py-4 border-b border-panel-border">
        <div>
          <h2 className="font-display text-2xl font-black uppercase tracking-[0.2em]">
            {title}
          </h2>
          {subtitle && (
            <p className="font-body text-xs text-slate-500 mt-1">{subtitle}</p>
          )}
        </div>
        <div className="flex items-center gap-2">
          <span
            className={`inline-block w-2 h-2 rounded-full ${
              live ? "bg-panel-ok animate-pulse" : "bg-slate-600"
            }`}
          />
          <span className="font-mono text-xs uppercase tracking-widest text-slate-500">
            {live ? "LIVE" : "IDLE"}
          </span>
        </div>
      </header>
      <div className="flex-1 px-6 py-4 overflow-hidden">{children}</div>
    </section>
  );
}
