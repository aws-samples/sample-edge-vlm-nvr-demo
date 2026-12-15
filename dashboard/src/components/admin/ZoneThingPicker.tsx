import { useZoneCalibrate } from "../../store/useZoneCalibrate";

export function ZoneThingPicker() {
  const thing = useZoneCalibrate((s) => s.thing);
  const setThing = useZoneCalibrate((s) => s.setThing);
  return (
    <div className="flex items-center gap-2">
      <span className="text-xs text-slate-400 uppercase tracking-widest">Thing</span>
      {(["nvr-live", "nvr-recorded"] as const).map((t) => (
        <button key={t} onClick={() => setThing(t)}
                className={`px-2 py-1 text-xs rounded ${thing === t
                  ? "bg-panel-accent text-panel-bg"
                  : "bg-slate-800 text-slate-400 hover:text-panel-accent"}`}>
          {t}
        </button>
      ))}
    </div>
  );
}
