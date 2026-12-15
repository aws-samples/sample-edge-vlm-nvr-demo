import { Sparkles, AlertTriangle, Clock } from "lucide-react";
import { useBoothInsightStore } from "../../store/useBoothInsightStore";
import { useZoneMetricsStore } from "../../store/useZoneMetricsStore";

const SCENE_KO: Record<string, string> = {
  idle: "한산", passing: "통행", browsing: "관심", queueing: "대기",
  engaged: "응대중", crowded: "혼잡", unknown: "분석중",
};

const SERVICE_KO: Record<string, string> = {
  staffed: "응대 가능", gap: "응대 공백", busy: "응대 중", unknown: "확인 불가",
};

const TRIGGER_KO: Record<string, string> = {
  periodic: "정기", dwell: "체류", burst: "급증",
};

const SEVERITY_CLS: Record<string, string> = {
  info: "bg-sky-500/10 border-sky-500/40 text-sky-200",
  warn: "bg-amber-500/10 border-amber-500/40 text-amber-200",
  danger: "bg-rose-500/15 border-rose-500/60 text-rose-100 animate-pulse",
};

export function LatestNarrativeCard() {
  const scene = useBoothInsightStore((s) => s.scene_label);
  const narratorService = useBoothInsightStore((s) => s.service_state);
  const engagement = useBoothInsightStore((s) => s.engagement_level);
  const visitor = useBoothInsightStore((s) => s.visitor_count_est);
  const narratorStaff = useBoothInsightStore((s) => s.staff_visible);
  const summary = useBoothInsightStore((s) => s.summary);
  const recommendation = useBoothInsightStore((s) => s.recommendation);
  const highlight = useBoothInsightStore((s) => s.highlight);
  const evidence = useBoothInsightStore((s) => s.evidence);
  const anomaly = useBoothInsightStore((s) => s.anomaly);
  const capturedAt = useBoothInsightStore((s) => s.capturedAt);
  const latencyMs = useBoothInsightStore((s) => s.latencyMs);
  const lastTrigger = useBoothInsightStore((s) => s.lastTrigger);

  // zone_metrics(5초 cadence)를 신뢰원으로. Pegasus narrative가 풍경 묘사를 내도
  // 운영 평가는 항상 zone count 기반으로 override.
  const z = useZoneMetricsStore((s) => s.zones);
  const engageCount = z.zone_engage.current;
  const staffCount = z.zone_staff?.current ?? 0;
  const approachCount = z.zone_approach?.current ?? 0;
  const service: string =
    engageCount > 0 && staffCount === 0 ? "gap"
    : engageCount > 0 && staffCount > 0 ? "busy"
    : staffCount > 0 || approachCount > 0 ? "staffed"
    : narratorService;
  const staff = staffCount > 0 || narratorStaff;

  if (!scene && !capturedAt) {
    return (
      <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-4">
        <div className="flex items-center gap-2 text-xs uppercase tracking-widest text-slate-500 mb-2">
          <Sparkles size={14} /> 최신 분석
        </div>
        <div className="text-slate-500 text-sm">분석 대기 중…</div>
      </div>
    );
  }

  const isGap = service === "gap";
  const isAnomaly = anomaly && anomaly.severity === "danger";

  // 상단 zone 뱃지 — 운영 상태 한눈에 (작은 칩).
  const sceneKo = scene ? (SCENE_KO[scene] ?? scene) : "분석중";
  const serviceKo = SERVICE_KO[service] ?? service;
  const zoneBadge =
    service === "gap"
      ? `⚠ 응대 공백 · 응대권 ${engageCount} / 직원 ${staffCount}`
      : service === "busy"
        ? `응대 진행 중 · 응대권 ${engageCount} / 직원 ${staffCount}${approachCount > 0 ? ` · 대기 ${approachCount}` : ""}`
        : service === "staffed"
          ? `응대 가능 · 직원 ${staffCount}${approachCount > 0 ? ` · 접근 ${approachCount}` : ""}`
          : `${sceneKo} · ${serviceKo}`;

  // 큰 본문은 Pegasus narrative — "응대가 어떻게 이루어지고 있는지" 2~3문장.
  // 비어있으면 recommendation, 그것도 없으면 zone 폴백 한 문장.
  const fallbackBody =
    service === "gap" ? "응대권에 손님이 있지만 직원이 보이지 않습니다."
    : service === "busy" ? "응대권 손님과 직원이 만나 응대가 진행 중입니다."
    : service === "staffed" ? "직원이 응대 가능 상태로 대기 중입니다."
    : "통행 흐름만 관측됩니다.";
  // 헤더(zoneBadge)는 zone count로 service를 override하지만, summary/recommendation은
  // Pegasus가 *자기 service_state 관점*에서 쓴 문장이다. 둘이 어긋나면 한 카드 안에서
  // "응대권 1명/직원 2명"(헤더) ↔ "모두 비어있다"(본문) 같은 모순이 노출된다.
  // → Pegasus 판정이 zone 기반 판정과 다르면 그 텍스트를 신뢰하지 않고 zone 폴백 사용.
  const pegasusAgrees = narratorService === service;
  const narrativeBody = (pegasusAgrees && summary) || fallbackBody;
  // recommendation도 Pegasus 판정이 일치할 때만, 그리고 summary와 다를 때만 표시.
  const reco =
    pegasusAgrees && recommendation && recommendation !== summary
      ? recommendation
      : "";

  // highlight 칩과 evidence(관찰 근거)도 Pegasus 파생 텍스트다. service가 어긋나면
  // "직원이 보이지 않음"(Pegasus) ↔ 직원 2명(zone) 같은 모순이 그대로 노출되므로,
  // 불일치 시에는 Pegasus 텍스트를 버리고 zone count 기반 사실로 대체한다.
  const zoneEvidence = [
    `응대권 ${engageCount}명`,
    `직원 ${staffCount}명`,
    approachCount > 0 ? `접근권 ${approachCount}명 대기` : "",
  ].filter(Boolean);
  const effHighlight = pegasusAgrees ? highlight : [];
  const effEvidence = pegasusAgrees ? evidence : zoneEvidence;

  // 사용자 정보 줄: 시간 / trigger / latency / visitor / staff / engagement.
  const time = capturedAt ? capturedAt.slice(11, 19) : "";
  const meta = [
    time && `🕒 ${time}`,
    `${TRIGGER_KO[lastTrigger] ?? lastTrigger}`,
    latencyMs > 0 && `${latencyMs}ms`,
    `${visitor}명`,
    staff ? "직원 ◯" : "직원 ✕",
    `engagement: ${engagement}`,
  ].filter(Boolean);

  const containerCls = isAnomaly
    ? "border-rose-500/70 bg-rose-500/10"
    : isGap
      ? "border-rose-500/50 bg-rose-500/5"
      : "border-slate-700 bg-slate-900/60";

  return (
    <div className={`rounded-lg border p-4 ${containerCls} flex flex-col gap-3`}>
      {/* anomaly 배너 */}
      {anomaly && (
        <div
          className={`flex items-center gap-2 px-3 py-1.5 rounded-md border text-xs ${SEVERITY_CLS[anomaly.severity] ?? SEVERITY_CLS.info}`}
        >
          <AlertTriangle size={14} />
          <span className="font-medium">{anomaly.label}</span>
          <span className="ml-auto uppercase tracking-wider text-[10px] opacity-70">
            {anomaly.severity}
          </span>
        </div>
      )}

      {/* 헤더 */}
      <div className="flex items-center gap-2 text-[10px] uppercase tracking-widest text-slate-500">
        <Sparkles size={12} />
        <span>최신 분석</span>
        <span className="ml-auto flex items-center gap-1 text-slate-500 font-mono normal-case tracking-normal">
          <Clock size={10} />
          {meta.join(" · ")}
        </span>
      </div>

      {/* 운영 상태 뱃지 — zone 기반 작은 칩 */}
      <div
        className={`inline-flex self-start px-2.5 py-1 rounded-md border text-xs font-medium ${
          isGap
            ? "border-rose-500/60 bg-rose-500/15 text-rose-200 animate-pulse"
            : service === "busy"
              ? "border-amber-500/40 bg-amber-500/10 text-amber-200"
              : service === "staffed"
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                : "border-slate-700 bg-slate-800/40 text-slate-300"
        }`}
      >
        {zoneBadge}
      </div>

      {/* Pegasus narrative — 응대가 어떻게 이루어지는지 묘사 */}
      <p
        className={`text-base leading-relaxed whitespace-pre-wrap ${
          isGap ? "text-rose-100" : "text-slate-100"
        }`}
      >
        {narrativeBody}
      </p>

      {/* 행동 권고 — recommendation이 summary와 다를 때 */}
      {reco && (
        <div className="px-3 py-2 rounded-md bg-slate-800/60 border border-slate-700 text-sm text-slate-200">
          <span className="text-[10px] uppercase tracking-widest text-slate-500 mr-2">
            권고
          </span>
          {reco}
        </div>
      )}

      {/* highlight 칩 — 헤드라인성 한 줄 단서 */}
      {effHighlight.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {effHighlight.map((h, i) => (
            <span
              key={i}
              className="px-2 py-0.5 rounded-full text-[11px] bg-slate-800/80 border border-slate-700 text-slate-300"
            >
              {h}
            </span>
          ))}
        </div>
      )}

      {/* evidence — 운영자 검증용 상세 근거 */}
      {effEvidence.length > 0 && (
        <div className="border-t border-slate-800 pt-3">
          <div className="text-[10px] uppercase tracking-widest text-slate-500 mb-1.5">
            관찰 근거
          </div>
          <ul className="space-y-1 text-xs text-slate-400">
            {effEvidence.map((e, i) => (
              <li key={i} className="flex gap-2">
                <span className="text-slate-600">·</span>
                <span className="leading-relaxed">{e}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
