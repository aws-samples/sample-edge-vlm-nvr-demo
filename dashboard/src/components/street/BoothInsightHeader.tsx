import { useBoothInsightStore } from "../../store/useBoothInsightStore";

export function BoothInsightHeader({ env }: { env: "live" | "recorded" }) {
  const captured = useBoothInsightStore((s) => s.capturedAt);
  const latency = useBoothInsightStore((s) => s.latencyMs);
  return (
    <div className="px-4 py-2 flex items-baseline justify-between border-b border-slate-800 bg-slate-950/60">
      <div className="flex items-baseline gap-2">
        <span className="font-display text-lg tracking-wide">Booth Vision Insight</span>
        <span className="text-[10px] uppercase tracking-widest text-slate-500">
          AWS Summit Seoul 2026 · {env}
        </span>
      </div>
      <div className="text-[10px] font-mono text-slate-500">
        {captured ? `last @ ${captured.slice(11, 19)} · ${latency}ms` : "waiting…"}
      </div>
    </div>
  );
}
