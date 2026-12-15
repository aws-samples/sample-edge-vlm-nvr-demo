import { useEffect, useRef, useState } from "react";
import { useZoneMetricsStore } from "../../store/useZoneMetricsStore";

// approach (좌+우)에 N초 이상 머물면 "응대 대기 손님"으로 본다.
const WAITING_THRESHOLD_S = 5;

type Status = "gap" | "busy" | "staffed" | "idle";

function statusOf(engage: number, staff: number, approach: number): Status {
  if (engage > 0 && staff === 0) return "gap";
  if (engage > 0 && staff > 0) return "busy";
  if (staff > 0 || approach > 0) return "staffed";
  return "idle";
}

const STATUS_META: Record<Status, { label: string; cls: string; bigCls: string }> = {
  gap: {
    label: "응대 공백",
    cls: "border-rose-500/70 bg-rose-500/10",
    bigCls: "text-rose-300 animate-pulse",
  },
  busy: {
    label: "응대 진행 중",
    cls: "border-amber-500/40 bg-amber-500/5",
    bigCls: "text-amber-200",
  },
  staffed: {
    label: "응대 가능",
    cls: "border-emerald-500/40 bg-emerald-500/5",
    bigCls: "text-emerald-200",
  },
  idle: {
    label: "한산",
    cls: "border-slate-700 bg-slate-900/40",
    bigCls: "text-slate-300",
  },
};

/**
 * 운영 KPI 카드 — engage/staff/approach zone 기반.
 * Pegasus narrative와 별개로 zone_metrics(5초 cadence)만 보고 즉시 판정.
 *
 * 표시:
 *  - 좌측: 큰 status (응대 공백 / 응대 중 / 응대 가능 / 한산) + 진행/공백 누적시간
 *  - 우측 4개 셀: 응대 / 직원 / 대기 / 통과
 */
export function ServiceKpiCard() {
  const z = useZoneMetricsStore((s) => s.zones);
  const engage = z.zone_engage.current;
  const staff = z.zone_staff?.current ?? 0;
  const approachLeft = z.zone_approach_left?.current ?? 0;
  const approachRight = z.zone_approach_right?.current ?? 0;
  const approach = z.zone_approach?.current ?? approachLeft + approachRight;

  const waiting = (z.zone_approach?.active_dwells_s ?? []).filter(
    (d) => d >= WAITING_THRESHOLD_S,
  ).length;
  const longestWait = z.zone_approach?.longest_active_dwell_s ?? 0;

  const status = statusOf(engage, staff, approach);
  const meta = STATUS_META[status];

  // status가 바뀐 시점부터의 경과 시간을 client-side로 카운트.
  // (edge dwell이 ByteTrack ID 끊김으로 0.5s씩만 잡히는 문제 회피)
  const [statusElapsedS, setStatusElapsedS] = useState(0);
  const lastStatusRef = useRef<Status>(status);
  const statusStartRef = useRef<number>(Date.now());
  useEffect(() => {
    if (lastStatusRef.current !== status) {
      lastStatusRef.current = status;
      statusStartRef.current = Date.now();
      setStatusElapsedS(0);
    }
    const t = setInterval(() => {
      setStatusElapsedS(Math.floor((Date.now() - statusStartRef.current) / 1000));
    }, 1000);
    return () => clearInterval(t);
  }, [status]);

  return (
    <div className={`rounded-lg border p-4 ${meta.cls}`}>
      <div className="text-[10px] uppercase tracking-widest text-slate-500 mb-2">
        실시간 응대 상태
      </div>
      <div className="flex items-end gap-4 mb-3">
        <div className={`text-2xl font-display tracking-tight ${meta.bigCls}`}>
          {meta.label}
        </div>
        <div className="text-xs text-slate-400 font-mono pb-1">
          {status === "gap" && `${statusElapsedS}s 째 공백`}
          {status === "busy" && `${statusElapsedS}s 째 응대 중`}
          {status === "staffed" && `${statusElapsedS}s 째 대기`}
          {status === "idle" && "—"}
        </div>
      </div>
      <div className="grid grid-cols-4 gap-2">
        <Cell label="응대" value={engage} unit="명" tone="emerald" />
        <Cell label="직원" value={staff} unit="명" tone={staff > 0 ? "rose" : "slate"} />
        <Cell label="대기" value={waiting} unit="명" tone={waiting > 0 ? "amber" : "slate"} />
        <Cell label="접근" value={approach} unit="명" tone="cyan" />
      </div>
      {(status === "gap" || waiting > 0) && (
        <div className="mt-3 pt-3 border-t border-slate-800">
          {status === "gap" && (
            <div className="text-xs text-rose-200 font-medium">
              ⚠ 직원 즉시 응대 필요 — 응대권에 {engage}명 대기
            </div>
          )}
          {status !== "gap" && waiting > 0 && (
            <div className="text-xs text-amber-200">
              📋 접근 손님 {waiting}명 (최장 {longestWait.toFixed(0)}s 대기)
            </div>
          )}
        </div>
      )}
    </div>
  );
}

type Tone = "emerald" | "rose" | "amber" | "cyan" | "slate";

const TONE_CLS: Record<Tone, { num: string; label: string }> = {
  emerald: { num: "text-emerald-300", label: "text-emerald-500/70" },
  rose:    { num: "text-rose-300",    label: "text-rose-500/70"    },
  amber:   { num: "text-amber-300",   label: "text-amber-500/70"   },
  cyan:    { num: "text-cyan-300",    label: "text-cyan-500/70"    },
  slate:   { num: "text-slate-400",   label: "text-slate-600"      },
};

function Cell({ label, value, unit, tone }: { label: string; value: number; unit: string; tone: Tone }) {
  const cls = TONE_CLS[tone];
  return (
    <div className="rounded-md bg-slate-900/60 border border-slate-800 px-2 py-2">
      <div className={`text-[10px] uppercase tracking-widest ${cls.label}`}>{label}</div>
      <div className={`text-2xl font-mono font-medium ${cls.num} leading-tight`}>
        {value}
        <span className="text-xs text-slate-500 ml-0.5">{unit}</span>
      </div>
    </div>
  );
}
