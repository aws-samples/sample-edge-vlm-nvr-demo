import type {
  GuideCardPayload,
  Urgency,
  WineEngagement,
} from "../../types/booth";
import { WineDetailPanel } from "./WineDetailPanel";

const URGENCY_COLOR: Record<Urgency, string> = {
  high: "text-red-400 border-red-500/50 bg-red-500/5",
  medium: "text-amber-300 border-amber-500/50 bg-amber-500/5",
  low: "text-emerald-300 border-emerald-500/50 bg-emerald-500/5",
};

const URGENCY_DOT: Record<Urgency, string> = {
  high: "🔴",
  medium: "🟡",
  low: "🟢",
};

const URGENCY_LABEL: Record<Urgency, string> = {
  high: "높음",
  medium: "중간",
  low: "낮음",
};

const ENGAGEMENT_LABEL: Record<WineEngagement, string> = {
  approach: "접근",
  inspect: "관찰",
  compare: "비교",
  hesitate: "망설임",
  decide: "결정 직전",
  leave: "이탈",
};

const ENGAGEMENT_ICON: Record<WineEngagement, string> = {
  approach: "🚶",
  inspect: "🔍",
  compare: "⚖️",
  hesitate: "🤔",
  decide: "✋",
  leave: "🚪",
};

/** Ordered phases shown as a 6-step "funnel" progress strip. The phase
 *  Pegasus reported is highlighted; earlier phases are dimmed-completed,
 *  later phases muted. `leave` is treated as a terminal off-funnel state
 *  and rendered solo. */
const FUNNEL_PHASES: WineEngagement[] = [
  "approach", "inspect", "compare", "hesitate", "decide",
];

/** Tailwind dot for a seal colour token from prompts.py:WINE_CATALOG. */
function sealDotClass(sealColor: string): string {
  switch (sealColor) {
    case "검은색": return "bg-slate-900 border-slate-500";
    case "청록색": return "bg-teal-500 border-teal-300";
    case "빨강색": return "bg-red-600 border-red-300";
    case "금색":   return "bg-amber-400 border-amber-200";
    default:       return "bg-slate-700 border-slate-500";
  }
}

export function GuideCard({
  card,
  hideWineDetail,
}: {
  card: GuideCardPayload;
  /** When the modal already renders a dedicated customer WineDetailPanel
   *  in another column, the GuideCard's internal staff variant duplicates
   *  the same info. Set true to drop the picked-wine chip + inner panel. */
  hideWineDetail?: boolean;
}) {
  const urgency = card.urgency;
  const lowConfidence = card.confidence < 0.3 && !card.fallback;
  const lowEngagement = card.still_moving === false;
  const engagement = card.engagement;
  const meta = hideWineDetail ? null : card.picked_wine_meta;

  return (
    <div
      className={`rounded-lg border p-6 overflow-y-auto h-full ${URGENCY_COLOR[urgency]} ${
        lowEngagement ? "opacity-70 saturate-50" : ""
      }`}
    >
      <div className="flex items-baseline gap-2 mb-1">
        <div className="font-display text-xl font-black text-white">
          🍷 AI 소믈리에 분석
        </div>
        {lowEngagement ? (
          <span
            data-testid="low-engagement-badge"
            className="font-mono text-[10px] uppercase tracking-widest text-slate-400"
          >
            저관여
          </span>
        ) : null}
      </div>
      <div className="font-mono text-[10px] text-slate-500 uppercase tracking-widest mb-4">
        {new Date(card.captured_at).toLocaleString("ko-KR")}
      </div>

      {meta ? (
        <div
          data-testid="picked-wine-chip"
          className="flex items-center gap-3 mb-4 rounded border border-slate-700 bg-slate-900/40 px-3 py-2"
        >
          <span
            aria-label={`실링: ${meta.seal_color}`}
            className={`shrink-0 w-3 h-3 rounded-full border ${sealDotClass(meta.seal_color)}`}
          />
          <div className="min-w-0 flex-1">
            <div className="font-display text-sm font-black text-white truncate">
              {meta.name}
            </div>
            <div className="font-mono text-[10px] text-slate-400">
              실링 {meta.seal_color} · 레이블 {meta.label_color}
            </div>
          </div>
          <span className="font-mono text-[10px] text-slate-500 uppercase tracking-widest">
            SKU {meta.code}
          </span>
        </div>
      ) : null}

      {meta ? (
        <div className="mb-4">
          <WineDetailPanel meta={meta} variant="staff" />
        </div>
      ) : card.picked_wine === "none" ? (
        <div className="mb-4 font-mono text-[10px] text-slate-500 uppercase">
          와인을 만지지 않음 — 단순 통과
        </div>
      ) : card.picked_wine === "unknown" ? (
        <div className="mb-4 font-mono text-[10px] text-amber-400 uppercase">
          ⚠ 실링 색 미확인 — 어느 와인인지 판별 못 함
        </div>
      ) : null}

      {engagement && engagement !== "leave" ? (
        <EngagementFunnel current={engagement} />
      ) : engagement === "leave" ? (
        <div
          data-testid="engagement-leave"
          className="mb-4 font-mono text-[10px] text-slate-500 uppercase tracking-widest"
        >
          {ENGAGEMENT_ICON.leave} {ENGAGEMENT_LABEL.leave} — 관심 없음
        </div>
      ) : null}

      <dl className="space-y-3 mb-5">
        <Row label="상황" value={card.situation} />
        <Row label="행동" value={card.behavior} />
        <Row label="추정" value={card.estimate} />
        <Row label="액션" value={card.action} highlight />
      </dl>

      <div className="flex items-center gap-3 pt-3 border-t border-slate-800">
        <span className="font-mono text-[10px] uppercase tracking-widest text-slate-500">
          긴급도
        </span>
        <span className="text-lg">{URGENCY_DOT[urgency]}</span>
        <span className="font-display text-base font-black">
          {URGENCY_LABEL[urgency]}
        </span>
        <span className="ml-auto font-mono text-[10px] text-slate-500 tabular-nums">
          confidence {(card.confidence * 100).toFixed(0)}%
        </span>
      </div>

      {card.fallback ? (
        <div className="mt-4 font-mono text-[10px] text-amber-400 uppercase">
          ⚠ Fallback mode — Pegasus 분석 실패. 수동 확인 권장.
        </div>
      ) : null}
      {lowConfidence ? (
        <div className="mt-4 font-mono text-[10px] text-slate-500 uppercase">
          ℹ low confidence — 직원 알림은 발송되지 않았습니다.
        </div>
      ) : null}
    </div>
  );
}

function EngagementFunnel({ current }: { current: WineEngagement }) {
  const idx = FUNNEL_PHASES.indexOf(current);
  return (
    <div className="mb-5">
      <div className="font-mono text-[10px] text-slate-500 uppercase tracking-widest mb-2">
        고객 의사결정 단계
      </div>
      <div
        data-testid="engagement-funnel"
        className="flex items-stretch gap-1"
      >
        {FUNNEL_PHASES.map((phase, i) => {
          const state =
            i < idx ? "past" : i === idx ? "current" : "future";
          const klass =
            state === "current"
              ? "bg-panel-accent text-panel-bg border-panel-accent"
              : state === "past"
              ? "bg-slate-800 text-slate-500 border-slate-700"
              : "bg-slate-900 text-slate-600 border-slate-800";
          return (
            <div
              key={phase}
              data-state={state}
              data-phase={phase}
              className={`flex-1 px-2 py-1 rounded border font-display text-[10px] uppercase tracking-widest text-center ${klass}`}
            >
              <div>{ENGAGEMENT_ICON[phase]}</div>
              <div className="font-mono">{ENGAGEMENT_LABEL[phase]}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Row({
  label,
  value,
  highlight,
}: {
  label: string;
  value: string;
  highlight?: boolean;
}) {
  return (
    <div className="flex gap-3">
      <dt className="w-[6ch] shrink-0 font-mono text-[11px] uppercase tracking-widest text-slate-500 pt-1">
        {label}
      </dt>
      <dd
        className={`flex-1 font-display text-base ${
          highlight ? "text-white font-black" : "text-slate-200"
        }`}
      >
        {value}
      </dd>
    </div>
  );
}
