import { useEffect, useState } from "react";
import { useAuth } from "../store/useAuth";
import { LoginForm } from "../components/admin/LoginForm";
import { DeploymentStatus } from "../components/admin/DeploymentStatus";
import { EventCounter } from "../components/admin/EventCounter";
import { CamerasSection } from "../components/admin/CamerasSection";
import { NvrControlSection } from "../components/admin/NvrControlSection";
import { ZonesSection } from "../components/admin/ZonesSection";

type Tab = "cameras" | "nvr" | "deployments" | "events" | "zones";

const TABS: { id: Tab; label: string }[] = [
  { id: "cameras", label: "Cameras" },
  { id: "nvr", label: "NVR Control" },
  { id: "deployments", label: "Deployments" },
  { id: "events", label: "Event Counts" },
  { id: "zones", label: "Zones" },
];

export function AdminPage() {
  const user = useAuth((s) => s.user);
  const restore = useAuth((s) => s.restore);
  const signOut = useAuth((s) => s.signOut);
  const [restored, setRestored] = useState(false);
  const [tab, setTab] = useState<Tab>("cameras");

  useEffect(() => {
    restore();
    setRestored(true);
  }, [restore]);

  if (!restored) return null;
  if (!user) {
    return (
      <div className="h-full flex items-center justify-center">
        <LoginForm />
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col overflow-hidden">
      <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800">
        <div className="flex items-center gap-2">
          {TABS.map((t) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              className={`px-3 py-1 font-display text-xs uppercase tracking-widest rounded ${
                tab === t.id
                  ? "bg-panel-accent text-panel-bg"
                  : "bg-slate-800 text-slate-400 hover:text-panel-accent"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-3">
          <div className="font-display text-xs text-slate-400">
            Admin · <span className="text-panel-accent">{user.username}</span>
          </div>
          <button
            onClick={signOut}
            className="font-display text-xs uppercase tracking-widest text-slate-500 hover:text-panel-accent"
          >
            Sign out
          </button>
        </div>
      </div>
      <div className="flex-1 min-h-0 overflow-auto">
        {tab === "deployments" && <DeploymentStatus pendingDeploymentId={null} />}
        {tab === "events" && <EventCounter />}
        {tab === "cameras" && <CamerasSection />}
        {tab === "nvr" && <NvrControlSection />}
        {tab === "zones" && <ZonesSection />}
      </div>
    </div>
  );
}
