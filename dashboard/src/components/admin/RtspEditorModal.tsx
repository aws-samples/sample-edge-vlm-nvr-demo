import { useState } from "react";
import { updateRtsp } from "../../api/cameras";

const RTSP_RE = /^rtsp:\/\/\S{3,500}$/i;

export function RtspEditorModal({
  cameraName,
  initialUrl,
  onClose,
  onSaved,
}: {
  cameraName: string;
  initialUrl: string;
  onClose: () => void;
  onSaved: (url: string) => void;
}) {
  const [url, setUrl] = useState(initialUrl);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const valid = RTSP_RE.test(url);

  const save = async () => {
    if (!valid || saving) return;
    setSaving(true);
    setErr(null);
    try {
      await updateRtsp(cameraName, url);
      onSaved(url);
      onClose();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "save failed");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/60 z-50 flex items-center justify-center p-4">
      <div className="bg-panel-bg border border-slate-800 rounded-lg w-full max-w-lg p-5">
        <div className="font-display text-sm uppercase tracking-widest text-panel-accent mb-3">
          {cameraName} · RTSP URL
        </div>
        <input
          type="text"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="rtsp://..."
          className="w-full font-mono text-sm bg-slate-900 border border-slate-700 rounded px-3 py-2 text-slate-200"
        />
        {!valid && url.length > 0 && (
          <div className="mt-2 font-mono text-[11px] text-amber-400">
            형식 오류 — rtsp:// 로 시작하고 3자 이상이어야 합니다.
          </div>
        )}
        {err && (
          <div className="mt-2 font-mono text-[11px] text-red-400">{err}</div>
        )}
        <div className="mt-4 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="px-3 py-1 text-xs font-display uppercase text-slate-400 hover:text-panel-accent"
          >
            취소
          </button>
          <button
            onClick={save}
            disabled={!valid || saving}
            className="px-3 py-1 text-xs font-display uppercase rounded bg-panel-accent text-panel-bg disabled:opacity-50"
          >
            {saving ? "적용 중…" : "적용"}
          </button>
        </div>
      </div>
    </div>
  );
}
