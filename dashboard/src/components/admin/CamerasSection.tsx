import { useEffect, useState } from "react";
import type { Camera, RtspCamera, RtspConfig } from "../../api/cameras";
import { listCameras, getRtspConfig } from "../../api/cameras";
import { CameraTile } from "../CameraTile";
import { HlsPlayer } from "../HlsPlayer";
import { getHlsSession } from "../../api/cameras";
import { RtspEditorModal } from "./RtspEditorModal";
import { useRtspStatusStore } from "../../store/useRtspStatusStore";

/**
 * Pill that surfaces the most recent RTSP hot-reload status published by
 * com.demo.kvs.producer on `demo/nvr/<device>/status/rtsp`.
 *
 * The producer emits `applying` synchronously from its update handler then
 * self-terminates so Greengrass restarts it; it does NOT publish a separate
 * `applied` confirmation. We therefore treat any `applying` entry older than
 * 60s as `applied` (best-effort UX — see Phase A spec). Errors are explicit.
 *
 * `entry === undefined` ⇒ no update has been observed in this session yet.
 */
function StatusPill({ camera }: { camera: string }) {
  const entry = useRtspStatusStore((s) => s.byCamera[camera]);
  if (!entry) {
    return <span className="font-mono text-[10px] text-slate-500">—</span>;
  }
  if (entry.status === "error") {
    return (
      <span
        className="font-display text-[10px] uppercase tracking-widest px-2 py-0.5 rounded bg-red-500/20 text-red-400 border border-red-500/40"
        title={entry.error}
      >
        ✗ ERROR
      </span>
    );
  }
  // status === "applying" — auto-stale into "applied" after 60s. We rely on
  // the surrounding 60s polling refresh to drive the visual transition rather
  // than spinning a setTimeout (Phase A: keep it simple).
  const ageMs = Date.now() - entry.appliedAt;
  if (ageMs > 60_000) {
    return (
      <span className="font-display text-[10px] uppercase tracking-widest px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-400 border border-emerald-500/40">
        ● APPLIED
      </span>
    );
  }
  return (
    <span className="font-display text-[10px] uppercase tracking-widest px-2 py-0.5 rounded bg-cyan-500/20 text-cyan-400 border border-cyan-500/40 animate-pulse">
      ⟳ APPLYING
    </span>
  );
}

export function CamerasSection() {
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<Camera | null>(null);
  const [selectedHls, setSelectedHls] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setLoading(true);
      const list = await listCameras();
      if (cancelled) return;
      setCameras(list);
      setLoading(false);
      if (list.length > 0 && !selected) setSelected(list[0]);
    };
    void load();
    const t = setInterval(load, 30_000); // refresh camera list every 30s
    return () => {
      cancelled = true;
      clearInterval(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    let cancelled = false;
    if (!selected || selected.status !== "ACTIVE") {
      setSelectedHls(null);
      return;
    }
    const load = async () => {
      const s = await getHlsSession(selected.stream_name, "LIVE");
      if (!cancelled) setSelectedHls(s.url);
    };
    void load();
    const t = setInterval(load, 4 * 60 * 1000);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, [selected]);

  const activeCount = cameras.filter((c) => c.status === "ACTIVE").length;

  return (
    <div className="flex flex-col gap-4 h-full">
      <div className="grid grid-cols-[2fr_1fr] gap-4 flex-1 min-h-0">
        {/* Featured viewer */}
        <section className="flex flex-col bg-panel-bg border border-panel-border rounded-lg overflow-hidden">
          <header className="flex items-center justify-between px-6 py-4 border-b border-panel-border">
            <div>
              <h2 className="font-display text-3xl font-black uppercase tracking-[0.25em] text-panel-accent">
                Featured
              </h2>
              <p className="font-mono text-xs text-slate-500 mt-1">
                {selected ? selected.stream_name : "no selection"}
              </p>
            </div>
            <div className="flex items-center gap-3 text-xs font-mono text-slate-400">
              <span className="uppercase tracking-widest">HLS · LIVE</span>
              {selectedHls && (
                <span className="px-2 py-0.5 rounded bg-panel-danger/20 border border-panel-danger/60 text-panel-danger font-display font-black uppercase tracking-widest animate-pulse">
                  ● LIVE
                </span>
              )}
            </div>
          </header>
          <div className="flex-1 bg-black">
            <HlsPlayer src={selectedHls} />
          </div>
          {selected && (
            <footer className="px-6 py-3 border-t border-panel-border flex items-center gap-6 text-xs font-mono text-slate-500">
              <span>ARN:</span>
              <span className="truncate text-slate-400">
                {selected.stream_arn}
              </span>
            </footer>
          )}
        </section>

        {/* Camera grid */}
        <section className="flex flex-col bg-panel-bg border border-panel-border rounded-lg overflow-hidden">
          <header className="flex items-center justify-between px-5 py-4 border-b border-panel-border">
            <div>
              <h2 className="font-display text-xl font-black uppercase tracking-[0.25em] text-slate-200">
                Cameras
              </h2>
              <p className="font-mono text-[11px] text-slate-500 mt-1">
                {loading ? "loading…" : `${activeCount}/${cameras.length} active`}
              </p>
            </div>
            <span className="font-mono text-[11px] uppercase tracking-widest text-slate-500">
              KVS · {cameras[0]?.data_retention_hours ?? 1}h
            </span>
          </header>
          <div className="flex-1 overflow-auto p-3 grid grid-cols-1 gap-3 auto-rows-min">
            {loading && cameras.length === 0 && (
              <div className="text-slate-600 text-sm font-mono px-2 py-4">
                Loading KVS streams…
              </div>
            )}
            {!loading && cameras.length === 0 && (
              <div className="text-slate-600 text-sm font-mono px-2 py-4">
                No KVS streams with prefix <code>demo-nvr-</code>
              </div>
            )}
            {cameras.map((c) => (
              <CameraTile
                key={c.stream_name}
                camera={c}
                selected={selected?.stream_name === c.stream_name}
                onSelect={() => setSelected(c)}
              />
            ))}
          </div>
        </section>
      </div>

      <RtspControlPanel />
    </div>
  );
}

function RtspControlPanel() {
  const [cfg, setCfg] = useState<RtspConfig | null>(null);
  const [editing, setEditing] = useState<RtspCamera | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const c = await getRtspConfig();
        if (!cancelled) setCfg(c);
      } catch {
        if (!cancelled) setCfg({ live: [], recorded: [] });
      }
    };
    void load();
    const t = setInterval(load, 60_000);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, []);

  const refresh = () => {
    getRtspConfig()
      .then(setCfg)
      .catch(() => {});
  };

  if (!cfg) {
    return (
      <section className="p-4 bg-panel-bg border border-panel-border rounded-lg">
        <div className="font-mono text-xs text-slate-500">
          RTSP 설정 로드 중…
        </div>
      </section>
    );
  }

  return (
    <section className="p-4 bg-panel-bg border border-panel-border rounded-lg">
      <h3 className="font-display text-sm uppercase tracking-widest text-panel-accent mb-3">
        RTSP 설정
      </h3>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div>
          <div className="font-display text-[11px] uppercase tracking-widest text-slate-400 mb-2">
            Live (외부 RTSP — 운영자 입력)
          </div>
          <ul className="space-y-1">
            {cfg.live.length === 0 && (
              <li className="text-xs font-mono text-slate-600">— 없음 —</li>
            )}
            {cfg.live.map((c) => (
              <li
                key={c.name}
                className="flex items-center justify-between gap-2 text-xs font-mono"
              >
                <div className="flex-1 min-w-0">
                  <div className="text-slate-300">{c.name}</div>
                  <div className="text-slate-500 truncate">
                    {c.rtsp_url || "—"}
                  </div>
                </div>
                <StatusPill camera={c.name} />
                <button
                  onClick={() => setEditing(c)}
                  className="px-2 py-0.5 rounded bg-panel-accent text-panel-bg uppercase text-[10px]"
                >
                  편집
                </button>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <div className="font-display text-[11px] uppercase tracking-widest text-slate-400 mb-2">
            Recorded (CCTV EC2 고정 — read-only)
          </div>
          <ul className="space-y-1">
            {cfg.recorded.length === 0 && (
              <li className="text-xs font-mono text-slate-600">— 없음 —</li>
            )}
            {cfg.recorded.map((c) => (
              <li key={c.name} className="text-xs font-mono">
                <div className="text-slate-300">{c.name}</div>
                <div className="text-slate-500 truncate">
                  {c.rtsp_url || "—"}
                </div>
              </li>
            ))}
          </ul>
        </div>
      </div>
      {editing && (
        <RtspEditorModal
          cameraName={editing.name}
          initialUrl={editing.rtsp_url}
          onClose={() => setEditing(null)}
          onSaved={refresh}
        />
      )}
    </section>
  );
}
