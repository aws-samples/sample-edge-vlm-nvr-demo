import { useZoneMetricsStore } from "../../store/useZoneMetricsStore";

export function ZoneOccupancyCard() {
  const z = useZoneMetricsStore((s) => s.zones);
  const staffCurrent = z.zone_staff?.current ?? 0;
  const engageCurrent = z.zone_engage.current;
  const max = Math.max(z.zone_aware.current, z.zone_approach.current, engageCurrent, staffCurrent, 1);
  const rows = [
    { id: "zone_aware",    label: "인식권", v: z.zone_aware.current,    color: "bg-cyan-500" },
    { id: "zone_approach", label: "접근",   v: z.zone_approach.current, color: "bg-amber-500" },
    { id: "zone_engage",   label: "응대",   v: engageCurrent,           color: "bg-emerald-500" },
    { id: "zone_staff",    label: "직원",   v: staffCurrent,            color: "bg-rose-500" },
  ];
  // 응대권에 사람 ∧ 직원존 비어있음 = 응대 공백 알람
  const isGap = engageCurrent > 0 && staffCurrent === 0;
  return (
    <div className={`rounded-lg border p-3 ${isGap ? "border-rose-500/60 bg-rose-500/5 animate-pulse" : "border-slate-800 bg-slate-900/40"}`}>
      <div className="flex items-center justify-between mb-2">
        <div className="text-[10px] uppercase tracking-widest text-slate-500">Zone 점유</div>
        {isGap && (
          <div className="text-[10px] font-medium text-rose-300 uppercase tracking-wider">⚠ 응대 공백</div>
        )}
      </div>
      <div className="space-y-2">
        {rows.map((r) => (
          <div key={r.id} className="flex items-center gap-2">
            <div className="w-12 text-xs text-slate-300">{r.label}</div>
            <div className="flex-1 bg-slate-800 rounded h-2 overflow-hidden">
              <div className={`h-full ${r.color}`} style={{ width: `${(r.v / max) * 100}%` }} />
            </div>
            <div className="w-6 text-right text-xs text-slate-200">{r.v}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
