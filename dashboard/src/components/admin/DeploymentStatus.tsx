import { useCallback, useEffect, useState } from "react";
import { adminApi, type Deployment } from "../../api/admin";

type Props = {
  pendingDeploymentId: string | null;
};

const TERMINAL = new Set([
  "COMPLETED",
  "FAILED",
  "CANCELED",
  "TIMED_OUT",
  "SUCCEEDED",
]);

export function DeploymentStatus({ pendingDeploymentId }: Props) {
  const [history, setHistory] = useState<Deployment[]>([]);
  const [pending, setPending] = useState<Deployment | null>(null);
  const [loading, setLoading] = useState(false);

  const fetchHistory = useCallback(async () => {
    try {
      const r = await adminApi.listDeployments();
      setHistory(r.deployments);
    } catch {
      /* non-fatal */
    }
  }, []);

  useEffect(() => {
    fetchHistory();
    const id = setInterval(fetchHistory, 10_000);
    return () => clearInterval(id);
  }, [fetchHistory]);

  useEffect(() => {
    if (!pendingDeploymentId) {
      setPending(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    async function poll() {
      while (!cancelled) {
        try {
          const d = await adminApi.getDeployment(pendingDeploymentId!);
          if (cancelled) return;
          setPending(d);
          const status = d.deploymentStatus ?? "";
          if (TERMINAL.has(status.toUpperCase())) {
            setLoading(false);
            fetchHistory();
            return;
          }
        } catch {
          /* retry */
        }
        await new Promise((r) => setTimeout(r, 2000));
      }
    }
    poll();
    return () => {
      cancelled = true;
    };
  }, [pendingDeploymentId, fetchHistory]);

  return (
    <section className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
      <h2 className="font-display uppercase tracking-widest text-sm text-panel-accent mb-3">
        Deployments
      </h2>
      {pending && (
        <div className="mb-3 rounded border border-slate-700 p-2 text-xs">
          <div className="flex items-center gap-2">
            {loading && <Spinner />}
            <span className="font-mono text-slate-300">
              {pending.deploymentId.slice(0, 8)}…
            </span>
            <StatusBadge status={pending.deploymentStatus} />
          </div>
          {pending.deploymentName && (
            <div className="mt-1 text-[11px] text-slate-500">
              {pending.deploymentName}
            </div>
          )}
        </div>
      )}
      <ul className="space-y-1 max-h-64 overflow-auto">
        {history.map((d) => (
          <li
            key={d.deploymentId}
            className="text-[11px] flex items-center justify-between border-b border-slate-900 py-1"
          >
            <span className="font-mono text-slate-400 truncate max-w-[60%]">
              {d.deploymentName || d.deploymentId.slice(0, 8)}
            </span>
            <StatusBadge status={d.deploymentStatus} />
          </li>
        ))}
        {history.length === 0 && (
          <li className="text-[11px] text-slate-500 italic">
            No deployments yet.
          </li>
        )}
      </ul>
    </section>
  );
}

function StatusBadge({ status }: { status: string | undefined }) {
  const s = (status ?? "").toUpperCase();
  const color =
    s === "COMPLETED" || s === "SUCCEEDED"
      ? "bg-emerald-900/50 text-emerald-300 border-emerald-700"
      : s === "FAILED" || s === "CANCELED" || s === "TIMED_OUT"
      ? "bg-red-900/50 text-red-300 border-red-700"
      : "bg-slate-800 text-slate-300 border-slate-700";
  return (
    <span className={`border px-2 py-0.5 rounded text-[10px] ${color}`}>
      {s || "UNKNOWN"}
    </span>
  );
}

function Spinner() {
  return (
    <span className="inline-block w-3 h-3 rounded-full border-2 border-panel-accent border-t-transparent animate-spin" />
  );
}
