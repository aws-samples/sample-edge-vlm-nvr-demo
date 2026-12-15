import { NavLink, Outlet } from "react-router-dom";

const SUBTABS = [
  { to: "/recorded/street",   label: "Street" },
];

export function RecordedLayout() {
  return (
    <div className="h-full flex flex-col">
      <div className="flex items-center gap-2 px-4 pt-3 pb-2 border-b border-slate-800">
        {SUBTABS.map((t) => (
          <NavLink
            key={t.to}
            to={t.to}
            end={t.to === "/recorded/street"}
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
        <span className="ml-auto px-2 py-0.5 rounded bg-panel-warn/20 border border-panel-warn/60 text-panel-warn font-display text-[10px] font-black uppercase tracking-widest">
          ● RECORDED 모드 (사전 녹화 영상)
        </span>
      </div>
      <div className="flex-1 min-h-0 overflow-hidden">
        <Outlet />
      </div>
    </div>
  );
}
