import { describe, it, expect, beforeEach } from "vitest";
import { useStreetAnalyticsStore } from "./useStreetAnalyticsStore";

describe("useStreetAnalyticsStore — bbox fields", () => {
  beforeEach(() => {
    useStreetAnalyticsStore.getState().reset();
  });

  it("ingestDetection preserves bbox/label/confidence/frameW/frameH (live mode)", () => {
    const store = useStreetAnalyticsStore.getState();
    store.ingestDetection({
      epoch_ms: 1_700_000_000_000,
      cx: 0.5,
      cy: 0.5,
      label: "person",
      confidence: 0.87,
      bbox: [100, 200, 300, 500],
      frameW: 1280,
      frameH: 720,
    });
    const applied = useStreetAnalyticsStore.getState().detections;
    expect(applied).toHaveLength(1);
    expect(applied[0]).toMatchObject({
      epoch_ms: 1_700_000_000_000,
      cx: 0.5,
      cy: 0.5,
      label: "person",
      confidence: 0.87,
      bbox: [100, 200, 300, 500],
      frameW: 1280,
      frameH: 720,
    });
  });

  it("ingestDetection without bbox fields still works (legacy payload)", () => {
    const store = useStreetAnalyticsStore.getState();
    store.ingestDetection({ epoch_ms: 1_700_000_000_000, cx: 0.3, cy: 0.4 });
    const applied = useStreetAnalyticsStore.getState().detections;
    expect(applied).toHaveLength(1);
    expect(applied[0].bbox).toBeUndefined();
    expect(applied[0].label).toBeUndefined();
  });

  it("tick() promotes pending with bbox preserved", () => {
    const state = useStreetAnalyticsStore.getState();
    state.tick(1_700_000_000_000, "synced");
    state.ingestDetection({
      epoch_ms: 1_700_000_005_000,
      cx: 0.6,
      cy: 0.6,
      label: "car",
      confidence: 0.55,
      bbox: [400, 300, 800, 600],
      frameW: 1280,
      frameH: 720,
    });
    expect(useStreetAnalyticsStore.getState().detections).toHaveLength(0);
    expect(useStreetAnalyticsStore.getState().pendingDetections).toHaveLength(1);

    useStreetAnalyticsStore.getState().tick(1_700_000_010_000, "synced");
    const applied = useStreetAnalyticsStore.getState().detections;
    expect(applied).toHaveLength(1);
    expect(applied[0]).toMatchObject({
      label: "car",
      confidence: 0.55,
      bbox: [400, 300, 800, 600],
      frameW: 1280,
      frameH: 720,
    });
  });
});
