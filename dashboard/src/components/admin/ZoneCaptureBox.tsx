import { useState } from "react";
import { useZoneCalibrate } from "../../store/useZoneCalibrate";
import { StreetWebrtcPlayer } from "../street/StreetWebrtcPlayer";
import { getSignalingChannel } from "../../env/topology";
import { ZoneSuggestOverlay } from "./ZoneSuggestOverlay";
import { getSnapshot } from "../../api/zones";

export function ZoneCaptureBox() {
  const thing = useZoneCalibrate((s) => s.thing);
  const frameDataUrl = useZoneCalibrate((s) => s.frameDataUrl);
  const captureFrame = useZoneCalibrate((s) => s.captureFrame);
  const userPrompt = useZoneCalibrate((s) => s.userPrompt);
  const setUserPrompt = useZoneCalibrate((s) => s.setUserPrompt);
  const [error, setError] = useState<string | null>(null);
  const [capturing, setCapturing] = useState(false);
  const channel = getSignalingChannel(thing, "street");

  // Capture pulls a *raw* (pre-overlay) frame from S3. The edge
  // (street.analyze 1.1.3+) uploads snapshots/{thing}/latest.jpg every
  // ~5 minutes. This avoids feeding bbox/zone overlays into Claude when
  // generating zone polygon suggestions.
  const onCapture = async () => {
    setError(null);
    setCapturing(true);
    try {
      const b64 = await getSnapshot(thing);
      captureFrame(`data:image/jpeg;base64,${b64}`);
    } catch (e) {
      setError(String(e instanceof Error ? e.message : e));
    } finally {
      setCapturing(false);
    }
  };

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2">
        <button
          onClick={onCapture}
          disabled={capturing}
          className="px-3 py-1 rounded bg-panel-accent text-panel-bg text-xs uppercase tracking-widest disabled:opacity-50"
        >
          {capturing ? "Capturing…" : "Capture frame"}
        </button>
        <span className="text-[10px] text-slate-500">
          (raw S3 snapshot — refreshed every ~5 min by the edge)
        </span>
        {error && <span className="text-rose-400 text-xs">{error}</span>}
      </div>
      <div className="space-y-1">
        <label className="text-[10px] uppercase tracking-widest text-slate-500">
          커스텀 프롬프트 (선택) — AI에게 줄 추가 지시
        </label>
        <textarea
          value={userPrompt}
          onChange={(e) => setUserPrompt(e.target.value)}
          maxLength={500}
          rows={2}
          placeholder="예: 왼쪽 기둥 뒤 사각지대는 zone에서 제외하고, 응대존을 부스 정면 폭으로 더 좁혀줘"
          className="w-full rounded bg-slate-900/60 border border-slate-800 px-2 py-1 text-xs text-slate-200 placeholder:text-slate-600 focus:border-panel-accent focus:outline-none"
        />
        <div className="text-right text-[10px] text-slate-600">{userPrompt.length}/500</div>
      </div>
      <div className="grid grid-cols-2 gap-2">
        {/* live preview — annotated WebRTC for visual confirmation only */}
        <div className="relative">
          <div className="text-[10px] uppercase tracking-widest text-slate-500 mb-1">
            Live ({thing}, with overlays)
          </div>
          <div className="w-full aspect-video bg-black">
            <StreetWebrtcPlayer channelName={channel} />
          </div>
        </div>
        {/* captured frame */}
        <div>
          <div className="text-[10px] uppercase tracking-widest text-slate-500 mb-1">
            Captured frame
          </div>
          {frameDataUrl ? (
            <div className="relative w-full aspect-video">
              <img
                src={frameDataUrl}
                alt="captured"
                className="w-full h-full object-contain bg-black"
              />
              <ZoneSuggestOverlay />
            </div>
          ) : (
            <div className="w-full aspect-video bg-slate-900/40 border border-slate-800 flex items-center justify-center text-xs text-slate-500">
              아직 캡처 안 됨
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
