import { useBoothStore } from "../../store/useBoothStore";
import type { StaffNotification, Urgency } from "../../types/booth";

const URGENCY_DOT: Record<Urgency, string> = {
  high: "🔴",
  medium: "🟡",
  low: "🟢",
};

const ACTION_LABEL: Record<string, string> = {
  respond_now: "응대하러 가기",
  snooze: "잠시 후",
  ignore: "무시",
};

function fmtTime(iso: string): string {
  try {
    const d = new Date(iso);
    return `${d.getHours().toString().padStart(2, "0")}:${d
      .getMinutes()
      .toString()
      .padStart(2, "0")}`;
  } catch {
    return iso;
  }
}

function ActiveAlert({ n }: { n: StaffNotification }) {
  return (
    <div className="rounded-lg border border-panel-accent/50 bg-panel-accent/5 p-4">
      <div className="flex items-center gap-2 mb-3">
        <span className="text-lg">🔔</span>
        <span className="font-display text-xs font-black text-panel-accent uppercase tracking-widest">
          새 알림
        </span>
        <span className="ml-auto font-mono text-[10px] text-slate-500 tabular-nums">
          {fmtTime(n.captured_at)}
        </span>
      </div>

      <div className="space-y-2 mb-4">
        <Row label="위치" value={n.location} />
        <Row label="상황" value={n.summary} />
        <Row label="긴급도" value={`${URGENCY_DOT[n.urgency]} ${n.urgency}`} />
      </div>

      <div className="rounded border border-slate-700 bg-slate-900/40 p-3 mb-4">
        <div className="font-mono text-[10px] text-slate-500 uppercase tracking-widest mb-1">
          AI 추천 액션
        </div>
        <div className="font-display text-sm text-slate-200 leading-relaxed">
          {n.ai_recommendation}
        </div>
      </div>

      <div className="flex gap-2">
        {n.actions_offered.map((action) => (
          <button
            key={action}
            type="button"
            className={`flex-1 font-display text-xs font-black uppercase tracking-widest py-2 rounded ${
              action === "respond_now"
                ? "bg-panel-accent text-panel-bg"
                : "bg-slate-800 text-slate-300 hover:bg-slate-700"
            }`}
          >
            {ACTION_LABEL[action] ?? action}
          </button>
        ))}
      </div>
    </div>
  );
}

function HistoryList({ items }: { items: StaffNotification[] }) {
  if (items.length === 0) return null;
  return (
    <div className="mt-5">
      <div className="font-mono text-[10px] text-slate-500 uppercase tracking-widest mb-2">
        지난 알림 ({items.length})
      </div>
      <div className="space-y-1.5">
        {items.map((n) => (
          <div
            key={n.alert_id}
            className="flex items-center gap-2 font-mono text-[11px] text-slate-400"
          >
            <span className="tabular-nums text-slate-600 w-[5ch] shrink-0">
              {fmtTime(n.captured_at)}
            </span>
            <span className="shrink-0">{URGENCY_DOT[n.urgency]}</span>
            <span className="truncate">{n.summary}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function EmptyState() {
  return (
    <div className="h-full flex flex-col items-center justify-center text-center p-4">
      <div className="text-4xl mb-3 opacity-40">🔕</div>
      <div className="font-display text-sm text-slate-400 mb-1">
        직원 단말 대기 중
      </div>
      <div className="font-mono text-[10px] text-slate-600 uppercase tracking-widest">
        도움이 필요한 고객이 감지되면 알림이 표시됩니다
      </div>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex gap-3">
      <span className="w-[6ch] shrink-0 font-mono text-[10px] uppercase tracking-widest text-slate-500 pt-0.5">
        {label}
      </span>
      <span className="flex-1 font-display text-sm text-slate-200">
        {value}
      </span>
    </div>
  );
}

export function StaffTerminal() {
  const items = useBoothStore((s) => s.staffNotifications);
  if (items.length === 0) return <EmptyState />;
  const [active, ...rest] = items;
  return (
    <div className="h-full overflow-y-auto">
      <ActiveAlert n={active} />
      <HistoryList items={rest} />
    </div>
  );
}
