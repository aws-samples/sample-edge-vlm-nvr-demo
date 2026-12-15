import { useVideoClockStore } from "./useVideoClockStore";
import { useStreetEventsStore } from "./useStreetEventsStore";
import { useStreetAnalyticsStore } from "./useStreetAnalyticsStore";

let wired = false;

// App 마운트 시 1회. Zustand subscribe 로 VideoClock 변경을 받아
// 모든 street store 의 tick 을 호출. HMR 재호출에 안전하도록 flag 로 가드.
export function wireVideoClock(): void {
  if (wired) return;
  wired = true;

  useVideoClockStore.subscribe((s, prev) => {
    if (s.wallclockMs === prev.wallclockMs && s.mode === prev.mode) return;
    useStreetEventsStore.getState().tick(s.wallclockMs, s.mode);
    useStreetAnalyticsStore.getState().tick(s.wallclockMs, s.mode);
  });

  // Debug taps — devtools 콘솔에서 store 상태를 직접 확인할 수 있게 노출.
  // 부스 환경에서 E2E 검증 시 필요. Tree-shaking 우회를 위해 window 에 직접.
  if (typeof window !== "undefined") {
    const w = window as unknown as Record<string, unknown>;
    w.__videoClock__ = useVideoClockStore;
    w.__streetEvents__ = useStreetEventsStore;
    w.__streetAnalytics__ = useStreetAnalyticsStore;
  }
}
