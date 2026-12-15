import { describe, it, expect, beforeEach, vi } from "vitest";
import { useStreetAnalyticsStore } from "../useStreetAnalyticsStore";

const NOW = 2_000_000_000_000;

describe("useStreetAnalyticsStore (2-layer detections/results)", () => {
  beforeEach(() => {
    vi.spyOn(Date, "now").mockReturnValue(NOW);
    useStreetAnalyticsStore.getState().reset();
  });

  it("ingestDetection in live mode → applied immediately (used for heatmap)", () => {
    const st = useStreetAnalyticsStore.getState();
    st.ingestDetection({ epoch_ms: NOW, cx: 0.5, cy: 0.5 });
    expect(useStreetAnalyticsStore.getState().detections).toHaveLength(1);
  });

  it("ingestDetection in synced mode with future epoch → pending", () => {
    const st = useStreetAnalyticsStore.getState();
    st.tick(NOW - 5_000, "synced");
    st.ingestDetection({ epoch_ms: NOW, cx: 0.1, cy: 0.1 });
    expect(useStreetAnalyticsStore.getState().pendingDetections).toHaveLength(1);
    expect(useStreetAnalyticsStore.getState().detections).toHaveLength(0);
  });

  it("tick drains pendingDetections with epoch ≤ clock", () => {
    const st = useStreetAnalyticsStore.getState();
    st.tick(NOW - 10_000, "synced");
    st.ingestDetection({ epoch_ms: NOW - 8_000, cx: 0, cy: 0 });
    st.ingestDetection({ epoch_ms: NOW - 3_000, cx: 0, cy: 0 });
    st.tick(NOW - 5_000, "synced");
    const s = useStreetAnalyticsStore.getState();
    expect(s.detections).toHaveLength(1);
    expect(s.pendingDetections).toHaveLength(1);
  });

  it("ingestResult in synced mode defers current counts until clock catches up", () => {
    const st = useStreetAnalyticsStore.getState();
    st.tick(NOW - 10_000, "synced");
    st.ingestResult({
      person: 3, vehicleTotal: 0,
      vehicleCounts: { bicycle: 0, car: 0, motorcycle: 0, bus: 0, truck: 0 },
      epoch_ms: NOW,
    });
    // clock=NOW-10s, epoch=NOW → pending
    expect(useStreetAnalyticsStore.getState().currentPersonCount).toBe(0);
    st.tick(NOW + 1_000, "synced"); // clock catches up
    expect(useStreetAnalyticsStore.getState().currentPersonCount).toBe(3);
  });

  it("live tick drains everything", () => {
    const st = useStreetAnalyticsStore.getState();
    st.tick(NOW - 10_000, "synced");
    st.ingestDetection({ epoch_ms: NOW + 5_000, cx: 0.2, cy: 0.2 });
    st.tick(null, "live");
    expect(useStreetAnalyticsStore.getState().detections).toHaveLength(1);
    expect(useStreetAnalyticsStore.getState().pendingDetections).toHaveLength(0);
  });

  it("reset clears pending + applied", () => {
    const st = useStreetAnalyticsStore.getState();
    st.tick(NOW - 10_000, "synced");
    st.ingestDetection({ epoch_ms: NOW + 5_000, cx: 0, cy: 0 });
    st.reset();
    const s = useStreetAnalyticsStore.getState();
    expect(s.pendingDetections).toEqual([]);
    expect(s.detections).toEqual([]);
  });
});
