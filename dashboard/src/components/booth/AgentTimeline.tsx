import { useBoothStore } from "../../store/useBoothStore";
import type { AgentTimelineEvent, AgentTimelineTool } from "../../types/booth";

type ToolMeta = {
  label: string; // 한국어 짧은 표기
  icon: string;
  hint: string; // 영어/한국어 한 줄 설명
};

/**
 * 5-step Wine pipeline (spec §3 Cycle Lifecycle):
 *   detect → observe → fetch_clip → analyze → notify
 */
const TOOL_META: Record<AgentTimelineTool, ToolMeta> = {
  detect: {
    icon: "📍",
    label: "감지",
    hint: "와인 이동 감지 · DDB cycle dedupe",
  },
  observe: {
    icon: "👀",
    label: "관찰",
    hint: "5초 engagement 측정 (heartbeat 합산)",
  },
  fetch_clip: {
    icon: "🎬",
    label: "영상",
    hint: "T-5 ~ T+5 KVS 클립 (Zero Persistence)",
  },
  analyze: {
    icon: "🍷",
    label: "분석",
    hint: "Pegasus VLM · 4줄 분석 JSON",
  },
  notify: {
    icon: "📢",
    label: "알림",
    hint: "guide_card + staff_notification 발행",
  },
};

function isLowEngagementNotify(e: AgentTimelineEvent): boolean {
  if (e.tool !== "notify") return false;
  const r = e.result as { status?: string };
  return r?.status === "low_engagement";
}

function formatDetail(e: AgentTimelineEvent): string {
  const r = (e.result ?? {}) as Record<string, unknown>;
  switch (e.tool) {
    case "detect": {
      const cid = (r.cycle_id as string | undefined)?.slice(0, 8) ?? "—";
      const dup = r.status === "duplicate" ? " (duplicate)" : "";
      return `cycle_id=${cid}…${dup}`;
    }
    case "observe": {
      const still = r.still_engaged === true ? "yes" : "no";
      const ticks = (r.ticks_with_motion as number | undefined) ?? 0;
      return `still_engaged=${still} · ticks=${ticks}/5`;
    }
    case "fetch_clip": {
      const dur = (r.duration_s as number | undefined) ?? 10;
      const bytes = r.size_bytes as number | undefined;
      const kb = bytes != null ? `${(bytes / 1024).toFixed(0)} KB` : "—";
      return `${dur}s · ${kb}`;
    }
    case "analyze": {
      const urgency = (r.urgency as string | undefined) ?? "?";
      const conf = (r.confidence as number | undefined) ?? 0;
      return `urgency=${urgency} · confidence=${(conf * 100).toFixed(0)}%`;
    }
    case "notify": {
      if (r.status === "low_engagement") return "skipped — low engagement";
      const published = r.published === true;
      const staff = r.staff === true;
      return `published=${published ? "yes" : "no"} · staff=${staff ? "yes" : "no"}`;
    }
  }
}

function IdleTimeline() {
  return (
    <div className="h-full flex flex-col items-center justify-center text-center p-4">
      <div className="text-4xl mb-3 opacity-40">🧠</div>
      <div className="font-display text-sm text-slate-400 mb-1">
        추론 대기 중
      </div>
      <div className="font-mono text-[10px] text-slate-600 uppercase tracking-widest">
        손님이 와인 병을 들었다 놓으면 booth_wine_agent가 시작됩니다
      </div>
      <div className="mt-6 space-y-1.5 text-left w-full max-w-[280px]">
        {(Object.entries(TOOL_META) as [AgentTimelineTool, ToolMeta][]).map(
          ([k, m]) => (
            <div
              key={k}
              className="flex items-center gap-2 font-mono text-[10px] text-slate-600"
            >
              <span>{m.icon}</span>
              <span className="w-[5ch] shrink-0 text-slate-400">{m.label}</span>
              <span className="w-[12ch] shrink-0">{k}</span>
              <span className="text-slate-700 truncate">{m.hint}</span>
            </div>
          ),
        )}
      </div>
    </div>
  );
}

export function AgentTimeline({ events }: { events?: AgentTimelineEvent[] } = {}) {
  const storeTimeline = useBoothStore((s) => s.timeline);
  const timeline = events ?? storeTimeline;
  // events prop으로 호출된 경우(BoothEventModal 안)는 active cycle이라
  // idle 안내 패널이 거추장스럽다 — 빈 박스로 둔다.
  if (!timeline.length) {
    return events !== undefined ? <div className="h-full" /> : <IdleTimeline />;
  }

  return (
    <div className="h-full flex flex-col gap-2">
      {timeline.map((e, i) => {
        const meta = TOOL_META[e.tool];
        const isLast = i === timeline.length - 1;
        const lowEngage = isLowEngagementNotify(e);
        return (
          <div
            key={i}
            className={`rounded border p-2.5 transition-all ${
              lowEngage
                ? "border-red-500/60 bg-red-500/5"
                : isLast
                  ? "border-panel-accent/50 bg-panel-accent/5"
                  : "border-slate-700 bg-slate-900/40"
            }`}
          >
            <div className="flex items-center gap-2">
              <span className="text-base">{meta.icon}</span>
              <span className="font-display text-xs font-black text-panel-accent uppercase tracking-wider">
                {e.tool}
              </span>
              <span className="font-display text-[11px] text-slate-400">
                · {meta.label}
              </span>
              {lowEngage ? (
                <span className="ml-1 px-1.5 py-0.5 rounded bg-red-500/20 border border-red-500/60 font-display text-[9px] font-black text-red-300 uppercase tracking-widest">
                  저참여 — 종결
                </span>
              ) : null}
              <span className="ml-auto font-mono text-[10px] tabular-nums text-slate-500">
                +{(e.at_ms / 1000).toFixed(1)}s
              </span>
            </div>
            <div className="mt-1 font-mono text-[10px] text-slate-500 uppercase tracking-widest">
              {meta.hint}
            </div>
            <div className="mt-1 font-mono text-[11px] text-slate-300 break-words">
              → {formatDetail(e)}
            </div>
          </div>
        );
      })}
    </div>
  );
}
