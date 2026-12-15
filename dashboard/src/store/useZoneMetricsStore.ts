import { create } from "zustand";

export type ZoneStat = {
  current: number;
  passed_through_60s?: number;
  entered_60s?: number;
  avg_dwell_s: number;
  // 진행 중인 dwell들 (아직 zone 안에 있는 track) — 응대 대기 손님
  // 감지에 쓰인다. 옛 edge 버전은 안 보내므로 optional.
  active_dwells_s?: number[];
  longest_active_dwell_s?: number;
};

export type ZoneMetricsSnapshot = {
  ts: string;
  window_secs: number;
  zones: {
    zone_aware: ZoneStat;
    // 구형 payload 호환: 단일 approach. 현행 edge는 left/right로 분리 전송.
    zone_approach?: ZoneStat;
    // 부스 좌/우 진입 동선 분리 측정 (대시보드는 합산해 zone_approach로 노출).
    zone_approach_left?: ZoneStat;
    zone_approach_right?: ZoneStat;
    zone_engage: ZoneStat;
    zone_staff?: ZoneStat;  // 직원 카운터 존
  };
  line_pass: { l2r_60s: number; r2l_60s: number; total_60s: number };
  engagement_rate_60s: number | null;
  median_dwell_approach_s: number;
  peak_concurrent_60s: number;
};

// store가 외부에 노출하는 zones는 5-zone 신호를 합산한 4-zone 뷰.
// (zone_approach = left + right). 컴포넌트는 zone_approach 하나만 보면 된다.
type AggregatedZones = {
  zone_aware: ZoneStat;
  zone_approach: ZoneStat;
  zone_approach_left?: ZoneStat;
  zone_approach_right?: ZoneStat;
  zone_engage: ZoneStat;
  zone_staff?: ZoneStat;
};

type State = Omit<ZoneMetricsSnapshot, "zones"> & {
  zones: AggregatedZones;
  capturedAt: string;
  engagementSparkline: number[];
  apply: (snap: ZoneMetricsSnapshot) => void;
  reset: () => void;
};

function mergeApproach(
  left?: ZoneStat,
  right?: ZoneStat,
  legacy?: ZoneStat,
): ZoneStat {
  // legacy(zone_approach) 우선, 없으면 left+right 합산.
  if (legacy) return legacy;
  const l = left ?? { current: 0, avg_dwell_s: 0 };
  const r = right ?? { current: 0, avg_dwell_s: 0 };
  const dwellsL = l.active_dwells_s ?? [];
  const dwellsR = r.active_dwells_s ?? [];
  const all = [...dwellsL, ...dwellsR].sort((a, b) => b - a);
  const sum = (a?: number, b?: number) => (a ?? 0) + (b ?? 0);
  const avg = (() => {
    const aL = l.avg_dwell_s ?? 0;
    const aR = r.avg_dwell_s ?? 0;
    const cL = l.current ?? 0;
    const cR = r.current ?? 0;
    const total = cL + cR;
    return total > 0 ? (aL * cL + aR * cR) / total : 0;
  })();
  return {
    current: sum(l.current, r.current),
    entered_60s: sum(l.entered_60s, r.entered_60s),
    avg_dwell_s: Math.round(avg * 100) / 100,
    active_dwells_s: all,
    longest_active_dwell_s: all[0] ?? 0,
  };
}

const SPARK_CAP = 12;

const initial = {
  ts: "",
  window_secs: 60,
  zones: {
    zone_aware: { current: 0, passed_through_60s: 0, avg_dwell_s: 0, active_dwells_s: [], longest_active_dwell_s: 0 },
    zone_approach: { current: 0, entered_60s: 0, avg_dwell_s: 0, active_dwells_s: [], longest_active_dwell_s: 0 },
    zone_engage: { current: 0, entered_60s: 0, avg_dwell_s: 0, active_dwells_s: [], longest_active_dwell_s: 0 },
    zone_staff: { current: 0, entered_60s: 0, avg_dwell_s: 0, active_dwells_s: [], longest_active_dwell_s: 0 },
  },
  line_pass: { l2r_60s: 0, r2l_60s: 0, total_60s: 0 },
  engagement_rate_60s: null as number | null,
  median_dwell_approach_s: 0,
  peak_concurrent_60s: 0,
  capturedAt: "",
  engagementSparkline: [] as number[],
};

export const useZoneMetricsStore = create<State>((set) => ({
  ...initial,
  apply: (snap) =>
    set((s) => {
      const z = snap.zones;
      const aggregated: AggregatedZones = {
        zone_aware: z.zone_aware,
        zone_approach: mergeApproach(z.zone_approach_left, z.zone_approach_right, z.zone_approach),
        zone_approach_left: z.zone_approach_left,
        zone_approach_right: z.zone_approach_right,
        zone_engage: z.zone_engage,
        zone_staff: z.zone_staff,
      };
      return {
        ...snap,
        zones: aggregated,
        capturedAt: snap.ts,
        engagementSparkline: [
          ...(s.engagementSparkline.length >= SPARK_CAP
            ? s.engagementSparkline.slice(s.engagementSparkline.length - SPARK_CAP + 1)
            : s.engagementSparkline),
          snap.engagement_rate_60s ?? 0,
        ],
      };
    }),
  reset: () => set(initial),
}));
