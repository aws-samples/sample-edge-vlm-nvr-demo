import { NavLink, Outlet } from "react-router-dom";

const SUBTABS = [
  { to: "/live/street", label: "Street" },
];

export function LiveLayout() {
  return (
    <div className="h-full flex flex-col">
      <div className="flex items-center gap-2 px-4 pt-3 pb-2 border-b border-slate-800">
        {SUBTABS.map((t) => (
          <NavLink
            key={t.to}
            to={t.to}
            className={({ isActive }) =>
              `px-3 py-1 font-display text-xs uppercase tracking-widest rounded ${
                isActive
                  ? "bg-panel-accent text-panel-bg"
                  : "bg-slate-800 text-slate-400 hover:text-panel-accent"
              }`
            }
          >
            {t.label}
          </NavLink>
        ))}
        <span className="ml-auto font-mono text-[10px] uppercase tracking-widest text-slate-500">
          ● LIVE 모드 (실제 RTSP 카메라)
        </span>
      </div>
      <div className="flex-1 min-h-0 overflow-hidden">
        <Outlet />
      </div>
    </div>
  );
}
