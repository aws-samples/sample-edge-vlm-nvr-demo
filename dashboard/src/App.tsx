import { useEffect } from "react";
import { Routes, Route, Navigate, useLocation } from "react-router-dom";
import { Toaster } from "sonner";
import { MqttProvider } from "./providers/MqttProvider";
import { BoothEventModal } from "./components/booth/BoothEventModal";
import { useBoothToastStore } from "./store/useBoothToastStore";
import { useViewEnvStore } from "./store/useViewEnvStore";
import { Layout } from "./components/Layout";
import { LiveLayout } from "./components/layouts/LiveLayout";
import { RecordedLayout } from "./components/layouts/RecordedLayout";
import { StreetPage } from "./pages/StreetPage";
import { BoothPage } from "./pages/BoothPage";
import { AdminPage } from "./pages/AdminPage";
import { ReferencePage } from "./pages/ReferencePage";
import { wireVideoClock } from "./store/wireVideoClock";

function ViewEnvSync() {
  const { pathname } = useLocation();
  const setViewEnv = useViewEnvStore((s) => s.setViewEnv);
  useEffect(() => {
    if (pathname.startsWith("/live")) setViewEnv("live");
    else if (pathname.startsWith("/recorded")) setViewEnv("recorded");
    else setViewEnv(null);
  }, [pathname, setViewEnv]);
  return null;
}

export function App() {
  wireVideoClock();
  useEffect(() => {
    const t = window.setInterval(
      () => useBoothToastStore.getState().gcCycles(),
      60_000,
    );
    return () => window.clearInterval(t);
  }, []);
  return (
    <MqttProvider>
      <ViewEnvSync />
      <Toaster
        position="top-right"
        theme="dark"
        closeButton
        richColors
        expand
      />
      <BoothEventModal />
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Navigate to="/live/street" replace />} />
          <Route path="live" element={<LiveLayout />}>
            <Route index element={<Navigate to="/live/street" replace />} />
            <Route path="street" element={<StreetPage env="live" />} />
            <Route path="booth"  element={<BoothPage  env="live" />} />
          </Route>
          <Route path="recorded" element={<RecordedLayout />}>
            <Route index element={<Navigate to="/recorded/street" replace />} />
            <Route path="street"   element={<StreetPage  env="recorded" />} />
            <Route path="booth"    element={<BoothPage   env="recorded" />} />
          </Route>
          <Route path="admin" element={<AdminPage />} />
          <Route path="reference" element={<ReferencePage />} />
          {/* TODO(2026-05-23): drop redirects after 1주 호환 운영 */}
          <Route path="test/street" element={<Navigate to="/recorded/street" replace />} />
          <Route path="test/booth"  element={<Navigate to="/recorded/booth" replace />} />
          <Route path="test/*"      element={<Navigate to="/recorded" replace />} />
          <Route path="*" element={<Navigate to="/live/street" replace />} />
        </Route>
      </Routes>
    </MqttProvider>
  );
}
