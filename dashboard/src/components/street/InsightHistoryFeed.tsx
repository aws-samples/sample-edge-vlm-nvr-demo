import { useBoothInsightStore, type InsightSnapshot } from "../../store/useBoothInsightStore";

const SCENE_KO: Record<string, string> = {
  idle: "한산", passing: "통행", browsing: "관심", queueing: "대기",
  engaged: "응대중", crowded: "혼잡", unknown: "분석중",
};

const SERVICE_KO: Record<string, string> = {
  staffed: "응대 가능", gap: "응대 공백", busy: "응대 중", unknown: "확인 불가",
};

const SEVERITY_CLS: Record<string, string> = {
  info: "text-sky-300",
  warn: "text-amber-300",
  danger: "text-rose-300",
};

const TRIGGER_KO: Record<string, string> = {
  periodic: "정기", dwell: "체류", burst: "급증",
};

function summarize(h: InsightSnapshot): { headline: string; sub: string; danger: boolean } {
  const scene = SCENE_KO[h.scene_label] ?? h.scene_label;
  const service = SERVICE_KO[h.service_state] ?? h.service_state;
  const visitor = h.visitor_count_est ?? 0;
  const headline =
    h.anomaly?.label
      ? `⚠ ${h.anomaly.label}`
      : h.recommendation
        ? h.recommendation
        : `${scene} · ${service}`;
  const subBits = [
    `${visitor}명`,
    service,
    h.staff_visible ? "직원 ◯" : "직원 ✕",
    `${h.engagement_level}`,
    `(${TRIGGER_KO[h.lastTrigger] ?? h.lastTrigger})`,
  ];
  return {
    headline,
    sub: subBits.join(" · "),
    danger: h.anomaly?.severity === "danger" || h.service_state === "gap",
  };
}

export function InsightHistoryFeed() {
  // 최신 1건은 LatestNarrativeCard가 풀렌더 — 여기서는 그 다음부터 누적.
  // slice는 컴포넌트에서 수행 (selector에서 .slice 하면 매 렌더마다 새 배열 → 무한 루프).
  const fullHistory = useBoothInsightStore((s) => s.history);
  const history = fullHistory.slice(1);
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-3 min-h-0 overflow-y-auto">
      <div className="text-[10px] uppercase tracking-widest text-slate-500 mb-2 sticky top-0 bg-slate-900/80 py-1 -mx-3 px-3">
        분석 히스토리
      </div>
      <ul className="space-y-1.5 text-xs">
        {history.length === 0 && (
          <li className="text-slate-500">이전 기록 없음 — 데모가 막 시작됐거나 첫 분석 결과가 위에 표시 중입니다.</li>
        )}
        {history.map((h, i) => {
          const s = summarize(h);
          return (
            <li
              key={`${h.capturedAt}-${i}`}
              className={`flex flex-col gap-0.5 px-2 py-1 rounded ${
                s.danger ? "bg-rose-500/10 border border-rose-500/30" : ""
              }`}
            >
              <div className="flex items-center gap-2">
                <span className="text-slate-500 font-mono text-[10px] tabular-nums">
                  {h.capturedAt.slice(11, 19)}
                </span>
                <span
                  className={`font-medium ${
                    h.anomaly ? SEVERITY_CLS[h.anomaly.severity] ?? "text-slate-200" : "text-slate-200"
                  }`}
                >
                  {s.headline}
                </span>
              </div>
              <div className="text-[10px] text-slate-400 font-mono pl-[5.25rem]">{s.sub}</div>
              {h.highlight && h.highlight.length > 0 && (
                <ul className="text-[10px] text-slate-500 pl-[5.25rem] space-y-0.5">
                  {h.highlight.slice(0, 2).map((hl, k) => (
                    <li key={k}>· {hl}</li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
