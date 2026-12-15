import { useZoneMetricsStore } from "../../store/useZoneMetricsStore";

function Card({ title, value, sub }: { title: string; value: React.ReactNode; sub?: React.ReactNode }) {
  return (
    <div className="flex-1 rounded-md border border-slate-800 bg-slate-900/40 p-3 min-w-0">
      <div className="text-[10px] uppercase tracking-widest text-slate-500">{title}</div>
      <div className="text-2xl font-display mt-1 text-slate-100 truncate">{value}</div>
      {sub && <div className="text-xs text-slate-400 mt-1 truncate">{sub}</div>}
    </div>
  );
}

// 손님이 응대 영역(zone_approach)에 들어와 이 시간 이상 머물면 "대기 중"
// 으로 본다. 사람이 부스 앞에 잠깐 스쳐 지나간 것과 진짜 응대를 기다리는
// 것을 구분하기 위한 임계치.
const WAITING_THRESHOLD_S = 5;

export function BoothKpiStrip() {
  const aware = useZoneMetricsStore((s) => s.zones.zone_aware);
  const approach = useZoneMetricsStore((s) => s.zones.zone_approach);
  const engage = useZoneMetricsStore((s) => s.zones.zone_engage);
  const engagement = useZoneMetricsStore((s) => s.engagement_rate_60s);
  const median = useZoneMetricsStore((s) => s.median_dwell_approach_s);

  const approachActiveDwells = approach.active_dwells_s ?? [];
  const waitingCount = approachActiveDwells.filter((d) => d >= WAITING_THRESHOLD_S).length;
  const longestWaitS = approach.longest_active_dwell_s ?? 0;
  const staffShort = waitingCount > 0 && engage.current === 0;

  return (
    <div className="flex gap-2">
      <Card
        title="현재 통행"
        value={aware.current}
        sub={`60s 누적 ${aware.passed_through_60s ?? 0}명`}
      />
      <Card
        title="유입률 (60s)"
        value={engagement === null ? "—" : `${(engagement * 100).toFixed(0)}%`}
        sub={`접근 ${approach.entered_60s ?? 0} / 통과 ${aware.passed_through_60s ?? 0}`}
      />
      <Card
        title="체류 중앙값"
        value={`${median.toFixed(1)}s`}
        sub="응대 영역 다녀간 손님"
      />
      <Card
        title={staffShort ? "대기 손님 ⚠" : "대기 손님"}
        value={waitingCount}
        sub={
          waitingCount > 0
            ? `최장 ${longestWaitS.toFixed(0)}s · 응대 ${engage.current}명`
            : `현재 응대 영역 ${approach.current}명`
        }
      />
      <Card
        title="현재 응대"
        value={engage.current}
        sub={engage.current === 0 ? "직원 없음" : "응대 중"}
      />
    </div>
  );
}
