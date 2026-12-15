import { useState } from "react";
import { useZoneCalibrate } from "../../store/useZoneCalibrate";
import { suggestZones, applyZones } from "../../api/zones";

export function ZoneSuggestActions() {
  const thing = useZoneCalibrate((s) => s.thing);
  const frameDataUrl = useZoneCalibrate((s) => s.frameDataUrl);
  const userPrompt = useZoneCalibrate((s) => s.userPrompt);
  const suggestedZones = useZoneCalibrate((s) => s.suggestedZones);
  const suggestedLinePass = useZoneCalibrate((s) => s.suggestedLinePass);
  const setSuggestion = useZoneCalibrate((s) => s.setSuggestion);
  const beginApply = useZoneCalibrate((s) => s.beginApply);
  const applyDone = useZoneCalibrate((s) => s.applyDone);
  const setApplyError = useZoneCalibrate((s) => s.setApplyError);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function doSuggest() {
    if (!frameDataUrl) return;
    setBusy(true); setErr(null);
    try {
      const b64 = frameDataUrl.split(",")[1];
      const resp = await suggestZones(thing, b64, userPrompt);
      setSuggestion(resp);
    } catch (e) {
      setErr(String(e));
    } finally {
      setBusy(false);
    }
  }

  async function doApply() {
    if (!suggestedZones || !suggestedLinePass) return;
    beginApply();
    try {
      const r = await applyZones(thing, suggestedZones, suggestedLinePass);
      applyDone(r.deploymentId);
    } catch (e) {
      setApplyError(String(e));
    }
  }

  return (
    <div className="flex items-center gap-2">
      <button onClick={doSuggest} disabled={!frameDataUrl || busy}
              className="px-3 py-1 rounded bg-slate-800 text-panel-accent text-xs uppercase tracking-widest disabled:opacity-50">
        {busy ? "Suggesting…" : suggestedZones ? "Suggest again" : "Suggest zones with AI"}
      </button>
      <button onClick={doApply} disabled={!suggestedZones}
              className="px-3 py-1 rounded bg-panel-accent text-panel-bg text-xs uppercase tracking-widest disabled:opacity-50">
        Apply
      </button>
      {err && <span className="text-rose-400 text-xs">{err}</span>}
    </div>
  );
}
