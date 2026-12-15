import { useEffect, useState } from "react";
import type { Camera } from "../api/cameras";
import { getHlsSession } from "../api/cameras";
import { HlsPlayer } from "./HlsPlayer";

type Props = {
  camera: Camera;
  selected?: boolean;
  onSelect?: () => void;
};

export function CameraTile({ camera, selected, onSelect }: Props) {
  const [hlsUrl, setHlsUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    if (camera.status !== "ACTIVE") {
      setHlsUrl(null);
      return;
    }
    const refresh = async () => {
      try {
        const session = await getHlsSession(camera.stream_name, "LIVE");
        if (!cancelled) {
          setHlsUrl(session.url);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) setError(String(err));
      }
    };
    void refresh();
    // HLS session expires in ~5min; refresh every 4min
    const t = setInterval(refresh, 4 * 60 * 1000);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, [camera.stream_name, camera.status]);

  const statusColor =
    camera.status === "ACTIVE"
      ? "bg-panel-ok shadow-neon-green"
      : camera.status === "CREATING" || camera.status === "UPDATING"
        ? "bg-panel-warn animate-pulse"
        : "bg-panel-danger";

  return (
    <button
      onClick={onSelect}
      className={`group relative flex flex-col bg-black rounded-lg overflow-hidden border transition-all text-left ${
        selected
          ? "border-panel-accent shadow-neon-cyan scale-[1.02]"
          : "border-slate-800 hover:border-slate-600"
      }`}
    >
      <div className="aspect-video w-full">
        <HlsPlayer src={hlsUrl} onError={setError} />
      </div>
      <div className="flex items-center justify-between px-4 py-3 bg-panel-bg/80 backdrop-blur border-t border-slate-800">
        <div className="flex items-center gap-3 min-w-0">
          <span className={`w-2.5 h-2.5 rounded-full ${statusColor}`} />
          <div className="min-w-0">
            <div className="font-display text-sm font-black uppercase tracking-widest text-slate-100 truncate">
              {camera.stream_name}
            </div>
            <div className="font-mono text-[10px] uppercase tracking-widest text-slate-500">
              {camera.status} · {camera.data_retention_hours}h retention
            </div>
          </div>
        </div>
        {camera.status === "ACTIVE" && hlsUrl && (
          <span className="px-2 py-0.5 rounded bg-panel-danger/20 border border-panel-danger/60 text-panel-danger font-display text-[10px] font-black uppercase tracking-widest animate-pulse">
            LIVE
          </span>
        )}
      </div>
      {error && (
        <div className="absolute top-2 right-2 px-2 py-0.5 rounded bg-panel-danger/80 text-white font-mono text-[10px]">
          ERR
        </div>
      )}
    </button>
  );
}
