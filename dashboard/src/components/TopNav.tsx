import { NavLink } from "react-router-dom";

const TABS: { to: string; label: string }[] = [
  { to: "/live", label: "Live" },
  { to: "/recorded", label: "Recorded" },
  { to: "/admin", label: "Admin" },
  { to: "/reference", label: "Reference" },
];

export function TopNav() {
  return (
    <div className="inline-flex rounded-md border border-slate-700 overflow-hidden">
      {TABS.map((t) => (
        <NavLink
          key={t.to}
          to={t.to}
          className={({ isActive }) =>
            `px-4 py-1.5 font-display text-xs font-black uppercase tracking-widest transition-colors ${
              isActive
                ? "bg-panel-accent text-panel-bg"
                : "bg-transparent text-slate-400 hover:text-panel-accent"
            }`
          }
        >
          {t.label}
        </NavLink>
      ))}
    </div>
  );
}
