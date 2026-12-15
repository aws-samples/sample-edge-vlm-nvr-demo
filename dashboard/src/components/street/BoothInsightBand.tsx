import {
  Coffee, Wind, Eye, Users, MessageCircle, UsersRound,
  UserCheck, UserX, Loader2, HelpCircle,
} from "lucide-react";
import {
  useBoothInsightStore,
  type SceneLabel, type ServiceState, type EngagementLevel,
} from "../../store/useBoothInsightStore";
import { useZoneMetricsStore } from "../../store/useZoneMetricsStore";

// zone_approach에 이 시간 이상 머무는 손님은 "응대 대기" 로 본다.
// BoothKpiStrip의 WAITING_THRESHOLD_S와 같은 값을 사용.
const WAITING_THRESHOLD_S = 5;

const SCENE_ICON: Record<Exclude<SceneLabel, null>, React.ComponentType<{ size?: number }>> = {
  idle: Coffee, passing: Wind, browsing: Eye, queueing: Users,
  engaged: MessageCircle, crowded: UsersRound, unknown: HelpCircle,
};

const SCENE_LABEL_KO: Record<Exclude<SceneLabel, null>, string> = {
  idle: "한산", passing: "통행", browsing: "관심", queueing: "대기",
  engaged: "응대중", crowded: "혼잡", unknown: "분석중",
};

const SERVICE_META: Record<ServiceState, { icon: React.ComponentType<{ size?: number }>; label: string; cls: string }> = {
  staffed: { icon: UserCheck, label: "응대 가능", cls: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40" },
  gap:     { icon: UserX, label: "응대 공백",   cls: "bg-rose-500/20 text-rose-300 border-rose-500/40 animate-pulse" },
  busy:    { icon: Loader2, label: "응대 중",   cls: "bg-amber-500/20 text-amber-300 border-amber-500/40" },
  unknown: { icon: HelpCircle, label: "확인 불가", cls: "bg-slate-500/20 text-slate-300 border-slate-500/40" },
};

const ENGAGEMENT_BARS: Record<EngagementLevel, number> = {
  none: 0, low: 1, medium: 2, high: 4,
};

export function BoothInsightBand() {
  const scene = useBoothInsightStore((s) => s.scene_label);
  const narratorService = useBoothInsightStore((s) => s.service_state);
  const engagement = useBoothInsightStore((s) => s.engagement_level);

  // zone_metrics 기반 실시간 응대 상태. narrator의 5-15초 주기 결과보다
  // 빠르게 (5초 cadence + 즉각 frame) 반영되어 사용자가 보는 영상과 카드를
  // 일치시킨다.
  const approach = useZoneMetricsStore((s) => s.zones.zone_approach);
  const engage = useZoneMetricsStore((s) => s.zones.zone_engage);
  const staffZone = useZoneMetricsStore((s) => s.zones.zone_staff);
  const waitingCount = (approach.active_dwells_s ?? []).filter(
    (d) => d >= WAITING_THRESHOLD_S,
  ).length;
  const longestWaitS = approach.longest_active_dwell_s ?? 0;
  const staffCount = staffZone?.current ?? 0;

  // 4-zone 모델 기반 service_state (street.analyze 1.1.5+):
  // - 응대권에 사람 ∧ 직원존 비어있음 → gap (가장 중요한 운영 알람)
  // - 응대권에 사람 ∧ 직원존에 직원 → busy (응대 진행 중)
  // - 응대권 비어있음 ∧ 직원존에 직원 → staffed (대기 가능)
  // - 응대권 비어있음 ∧ 직원존도 비어있음 → narrator 판정 신뢰
  let service: ServiceState = narratorService;
  if (engage.current > 0 && staffCount === 0) {
    service = "gap";
  } else if (engage.current > 0 && staffCount > 0) {
    service = "busy";
  } else if (engage.current === 0 && staffCount > 0) {
    service = "staffed";
  } else if (engage.current === 0 && waitingCount > 0) {
    // 응대권은 비어있지만 접근권에 대기 손님이 있고 직원이 안 보임 → gap
    if (staffCount === 0) service = "gap";
  }

  if (!scene) {
    return (
      <div className="h-16 flex items-center justify-center bg-slate-900/40 border-b border-slate-800 text-slate-400 text-sm">
        분석 대기 중…
      </div>
    );
  }

  const SceneIcon = SCENE_ICON[scene];
  const meta = SERVICE_META[service];
  const ServiceIcon = meta.icon;
  const bars = ENGAGEMENT_BARS[engagement];

  const detail =
    service === "gap"
      ? engage.current > 0
        ? `응대권 ${engage.current}명 · 직원 ${staffCount}명 · 즉시 배치 필요`
        : waitingCount > 0
          ? `대기 ${waitingCount}명 · 최장 ${longestWaitS.toFixed(0)}s · 직원 없음`
          : "직원 없음"
      : service === "busy"
        ? `응대권 ${engage.current}명 · 직원 ${staffCount}명 · 진행 중`
        : service === "staffed"
          ? `직원 ${staffCount}명 대기 · 응대권 ${engage.current}명`
          : "현황 확인 중";

  return (
    <div className="h-16 flex items-center justify-between px-4 bg-slate-900/60 border-b border-slate-800">
      <div className="flex items-center gap-3">
        <SceneIcon size={28} />
        <span className="text-lg font-display tracking-wide">{SCENE_LABEL_KO[scene]}</span>
      </div>
      <div className="flex flex-col items-center gap-1">
        <div
          aria-label={`service-state-${service}`}
          className={`flex items-center gap-2 px-3 py-1 rounded-md border text-xs font-medium ${meta.cls}`}
        >
          <ServiceIcon size={16} />
          {meta.label}
        </div>
        <span className="text-[10px] text-slate-400 font-mono">{detail}</span>
      </div>
      <div className="flex items-center gap-1" aria-label="engagement-meter">
        {Array.from({ length: 4 }).map((_, i) => (
          <div
            key={i}
            className={`w-2 h-6 rounded-sm ${i < bars ? "bg-cyan-400" : "bg-slate-700"}`}
          />
        ))}
      </div>
    </div>
  );
}
