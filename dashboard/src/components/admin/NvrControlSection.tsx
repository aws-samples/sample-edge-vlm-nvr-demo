import { useEffect, useState } from "react";
import { adminApi, type NvrInstance } from "../../api/admin";

export function NvrControlSection() {
  const [instances, setInstances] = useState<NvrInstance[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const refresh = async () => {
    try {
      const res = await adminApi.listNvrInstances();
      setInstances(res.instances);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "load failed");
    }
  };

  useEffect(() => {
    void refresh();
    const t = setInterval(refresh, 30_000);
    return () => clearInterval(t);
  }, []);

  const reboot = async (instance_id: string) => {
    if (!confirm(`Reboot ${instance_id}?`)) return;
    setBusy(`reboot:${instance_id}`);
    setMsg(null);
    try {
      await adminApi.rebootNvr(instance_id);
      setMsg(`Rebooting ${instance_id}…`);
      setTimeout(() => void refresh(), 2000);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "reboot failed");
    } finally {
      setBusy(null);
    }
  };

  const redeploy = async (thing_name: string) => {
    if (!confirm(`Re-trigger Greengrass deployment for ${thing_name}?`)) return;
    setBusy(`deploy:${thing_name}`);
    setMsg(null);
    try {
      const r = await adminApi.redeployNvr(thing_name);
      setMsg(`Deployment ${r.deployment_id} dispatched for ${thing_name}.`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "deploy failed");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="p-6 max-w-4xl">
      <div className="font-display text-lg text-panel-accent mb-4">NVR Control</div>
      {msg && (
        <div className="mb-3 px-3 py-2 rounded bg-slate-900 border border-slate-700 font-mono text-xs text-slate-200">
          {msg}
        </div>
      )}
      <table className="w-full text-sm">
        <thead className="text-left font-display text-[10px] uppercase tracking-widest text-slate-400">
          <tr>
            <th className="py-2 pr-4">Role</th>
            <th className="py-2 pr-4">Instance</th>
            <th className="py-2 pr-4">State</th>
            <th className="py-2 pr-4">Public IP</th>
            <th className="py-2 pr-4">Actions</th>
          </tr>
        </thead>
        <tbody className="font-mono text-xs">
          {instances.map((i) => {
            const role = i.name.endsWith("NvrLive")
              ? "live"
              : i.name.endsWith("NvrInstance")
              ? "recorded"
              : "?";
            const thingName =
              role === "live" ? "nvr-live" : role === "recorded" ? "nvr-recorded" : "";
            return (
              <tr key={i.instance_id} className="border-b border-slate-800">
                <td className="py-2 pr-4 uppercase text-slate-300">{role}</td>
                <td className="py-2 pr-4 text-slate-300">{i.instance_id}</td>
                <td className="py-2 pr-4">
                  <span
                    className={
                      i.state === "running"
                        ? "text-emerald-400"
                        : i.state === "rebooting"
                        ? "text-cyan-400 animate-pulse"
                        : "text-amber-400"
                    }
                  >
                    {i.state}
                  </span>
                </td>
                <td className="py-2 pr-4 text-slate-400">{i.public_ip || "—"}</td>
                <td className="py-2 pr-4 flex gap-2">
                  <button
                    onClick={() => reboot(i.instance_id)}
                    disabled={busy !== null}
                    className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/40 hover:bg-amber-500/30 disabled:opacity-40 uppercase text-[10px]"
                  >
                    Reboot
                  </button>
                  {thingName && (
                    <button
                      onClick={() => redeploy(thingName)}
                      disabled={busy !== null}
                      className="px-2 py-0.5 rounded bg-panel-accent/20 text-panel-accent border border-panel-accent/40 hover:bg-panel-accent/30 disabled:opacity-40 uppercase text-[10px]"
                    >
                      Redeploy GG
                    </button>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {instances.length === 0 && (
        <div className="mt-4 font-mono text-xs text-slate-500">불러오는 중…</div>
      )}
    </div>
  );
}
