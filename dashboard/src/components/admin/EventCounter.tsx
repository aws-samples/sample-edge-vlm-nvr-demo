import { useEffect, useState } from "react";
import { adminApi, type EventCounts } from "../../api/admin";

export function EventCounter() {
  const [data, setData] = useState<EventCounts | null>(null);
  const [minutes, setMinutes] = useState(5);

  useEffect(() => {
    let cancelled = false;
    async function tick() {
      try {
        const d = await adminApi.eventCounts(minutes);
        if (!cancelled) setData(d);
      } catch {
        /* non-fatal */
      }
    }
    tick();
    const id = setInterval(tick, 5_000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [minutes]);

  return (
    <section className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-display uppercase tracking-widest text-sm text-panel-accent">
          Events · last {minutes}m
        </h2>
        <select
          value={minutes}
          onChange={(e) => setMinutes(parseInt(e.target.value))}
          className="bg-slate-900 border border-slate-700 rounded text-xs px-2 py-1"
        >
          <option value={1}>1m</option>
          <option value={5}>5m</option>
          <option value={15}>15m</option>
          <option value={60}>60m</option>
        </select>
      </div>

      <Table title="events_by_type" rows={data?.events_by_type ?? {}} />
      <div className="mt-3">
        <Table title="counts_by_direction" rows={data?.counts_by_key ?? {}} />
      </div>
    </section>
  );
}

function Table({
  title,
  rows,
}: {
  title: string;
  rows: Record<string, number>;
}) {
  const entries = Object.entries(rows).sort((a, b) => b[1] - a[1]);
  return (
    <div>
      <div className="font-mono text-[11px] text-slate-500 mb-1">{title}</div>
      {entries.length === 0 ? (
        <div className="text-[11px] text-slate-600 italic">· no data ·</div>
      ) : (
        <div className="space-y-1">
          {entries.map(([k, v]) => (
            <div
              key={k}
              className="flex items-center gap-2 text-[11px] font-mono"
            >
              <span className="text-slate-300 flex-1 truncate">{k}</span>
              <div className="flex-1 h-1 bg-slate-800 rounded">
                <div
                  className="h-1 bg-panel-accent rounded"
                  style={{
                    width: `${Math.min(100, (v / Math.max(...entries.map(([, n]) => n))) * 100)}%`,
                  }}
                />
              </div>
              <span className="text-slate-200 w-8 text-right">{v}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
