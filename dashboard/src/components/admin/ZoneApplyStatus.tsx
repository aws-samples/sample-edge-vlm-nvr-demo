import { useZoneCalibrate } from "../../store/useZoneCalibrate";

export function ZoneApplyStatus() {
  const state = useZoneCalibrate((s) => s.applyState);
  const err = useZoneCalibrate((s) => s.applyError);
  const dep = useZoneCalibrate((s) => s.applyDeploymentId);
  if (state === "idle") return null;
  if (state === "applying") return <div className="text-xs text-slate-400">deployment 진행 중…</div>;
  if (state === "done") return <div className="text-xs text-emerald-400">deployment {dep} 생성됨. 5-10초 후 영상에 반영됩니다.</div>;
  if (state === "error") return <div className="text-xs text-rose-400">에러: {err}</div>;
  return null;
}
