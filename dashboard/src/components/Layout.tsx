import { Outlet } from "react-router-dom";
import { StatusBar } from "./StatusBar";

export function Layout() {
  return (
    <div className="h-screen flex flex-col bg-panel-bg text-slate-200 font-body overflow-hidden">
      <StatusBar />
      <main className="flex-1 overflow-hidden">
        <Outlet />
      </main>
    </div>
  );
}
