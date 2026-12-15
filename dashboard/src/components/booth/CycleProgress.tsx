import type { ActiveCycle } from "../../store/useBoothStore";

const TOTAL_TICKS = 5;

export function CycleProgress({ cycle }: { cycle: ActiveCycle }) {
  const ticks = Math.min(cycle.ticks, TOTAL_TICKS);
  const pct = Math.round((ticks / TOTAL_TICKS) * 100);
  const elapsed = Math.max(0, Math.floor((Date.now() - cycle.openedAt) / 1000));
  const moving = cycle.lastMoveAt !== null && Date.now() - cycle.lastMoveAt < 1500;

  return (
    <div className="h-full flex flex-col items-center justify-center text-center p-8">
      <div className="text-7xl mb-6 animate-pulse">🔍</div>
      <div className="font-display text-3xl font-black text-panel-accent mb-2">
        분석 중
      </div>
      <div className="font-display text-lg text-slate-300 mb-6">
        Pegasus 가 행동 시퀀스를 살펴보고 있어요
      </div>

      <div className="w-full max-w-sm space-y-3">
        <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
          <div
            data-testid="cycle-progress-bar"
            className="h-full bg-panel-accent transition-all duration-200"
            style={{ width: `${pct}%` }}
          />
        </div>
        <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-widest">
          <span className="text-slate-500">
            ticks <span className="text-slate-300 tabular-nums">{ticks}/{TOTAL_TICKS}</span>
          </span>
          <span className="text-slate-500">
            elapsed <span className="text-slate-300 tabular-nums">{elapsed}s</span>
          </span>
          <span className={moving ? "text-emerald-400" : "text-slate-600"}>
            {moving ? "● moving" : "○ idle"}
          </span>
        </div>
      </div>

      <div className="mt-8 font-mono text-[10px] text-slate-600 uppercase tracking-widest break-all max-w-xs">
        cycle {cycle.id}
      </div>
    </div>
  );
}
