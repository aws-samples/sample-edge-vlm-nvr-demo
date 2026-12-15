import { useMqttStore } from "../store/useMqttStore";
import { env } from "../env";
import { TopNav } from "./TopNav";

export function StatusBar() {
  const status = useMqttStore((s) => s.status);

  const statusColor =
    status === "connected"
      ? "bg-panel-ok shadow-neon-green"
      : status === "connecting"
        ? "bg-panel-warn animate-pulse"
        : "bg-panel-danger shadow-neon-red";

  return (
    <header className="flex items-center justify-between px-8 py-4 border-b border-panel-border bg-panel-bg">
      <div className="flex items-center gap-6">
        <h1 className="font-display text-3xl font-black tracking-widest text-panel-accent">
          VISION AI
        </h1>
        <span className="font-body text-sm text-slate-400">
          AWS Summit Seoul 2026 · Industry Village
        </span>
      </div>

      <div className="flex items-center gap-6 text-sm text-slate-300">
        <TopNav />
        <div className="flex items-center gap-2">
          <span className={`inline-block w-3 h-3 rounded-full ${statusColor}`} />
          <span className="uppercase tracking-widest font-semibold">
            MQTT · {status}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <span className="uppercase tracking-widest text-slate-500">MODE</span>
          <span className="font-mono text-panel-accent">{env.mqttMode}</span>
        </div>
        <span
          className="font-mono text-[10px] text-slate-500 tracking-widest"
          title={`build: ${__BUILD_TIME__}`}
        >
          v{__APP_VERSION__}·{__GIT_SHA__}
        </span>
      </div>
    </header>
  );
}
