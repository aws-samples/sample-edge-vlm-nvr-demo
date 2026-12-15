import { describe, it, expect, beforeEach, vi } from "vitest";
import { routeWineTopic } from "../MqttProvider";
import { useBoothStore } from "../../store/useBoothStore";
import { useBoothToastStore } from "../../store/useBoothToastStore";

vi.mock("sonner", () => ({
  toast: {
    info: vi.fn(), loading: vi.fn(), success: vi.fn(), dismiss: vi.fn(),
  },
}));

vi.mock("../../api/cameras", () => ({
  getHlsClipSession: vi.fn(async () => ({
    stream_name: "x", mode: "ON_DEMAND" as const,
    url: "u", expires_in_seconds: 1, issued_at: 0,
  })),
}));

const DETECT = {
  cycle_id: "1747276800-aaaaaaaaaaaa",
  camera_id: "booth-bar-recorded",
  detected_at: "2026-05-15T07:00:00.000Z",
  wine_count: 2,
  move_details: [],
};

const HB = {
  cycle_id: DETECT.cycle_id,
  tick: 1,
  moved_in_last_1s: true,
  total_moves_in_window: 1,
};

describe("routeWineTopic — wine.select routing (post dual-emit drop)", () => {
  beforeEach(() => {
    useBoothStore.getState().clear();
    useBoothStore.getState().setBoothEnv("recorded");
    useBoothToastStore.setState({
      cycles: {}, activeCycleId: null, modalCycleId: null, detectionRing: [],
    });
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-05-15T07:00:00.000Z"));
  });

  it("returns false for non-wine topics", () => {
    expect(routeWineTopic("demo/alert/line_crossing", {})).toBe(false);
    expect(routeWineTopic("demo/recorded/booth/guide_card", {})).toBe(false);
  });

  it("event topic with matching env opens a cycle in new store", () => {
    const handled = routeWineTopic(
      "demo/wine/booth-bar-recorded/event",
      DETECT,
    );
    expect(handled).toBe(true);
    const c = useBoothToastStore.getState().cycles[DETECT.cycle_id];
    expect(c).toBeDefined();
    // legacy store untouched
    expect(useBoothStore.getState().currentCycle).toBeNull();
  });

  it("event topic from any env opens a cycle (toasts are global per spec §3.4)", () => {
    const handled = routeWineTopic(
      "demo/wine/booth-bar-live/event",
      DETECT,
    );
    expect(handled).toBe(true);
    const c = useBoothToastStore.getState().cycles[DETECT.cycle_id];
    expect(c).toBeDefined();
    expect(c.env).toBe("live");
  });

  it("heartbeat with matching cycle_id transitions state to 'observing'", () => {
    routeWineTopic("demo/wine/booth-bar-recorded/event", DETECT);
    const handled = routeWineTopic(
      "demo/wine/booth-bar-recorded/heartbeat",
      HB,
    );
    expect(handled).toBe(true);
    const c = useBoothToastStore.getState().cycles[DETECT.cycle_id];
    expect(c).toBeDefined();
    expect(c.state).toBe("observing");
  });

  it("heartbeat with cross-env tag does not advance the recorded cycle", () => {
    // The store applyHeartbeat ignores when stored cycle.env mismatches arg.
    // Topic is global, but the store enforces env consistency per cycle.
    routeWineTopic("demo/wine/booth-bar-recorded/event", DETECT);
    routeWineTopic("demo/wine/booth-bar-live/heartbeat", HB);
    const c = useBoothToastStore.getState().cycles[DETECT.cycle_id];
    expect(c).toBeDefined();
    expect(c.state).toBe("detected");
  });

  it("cycle_end with matching cycle_id transitions state to 'uploading'", () => {
    routeWineTopic("demo/wine/booth-bar-recorded/event", DETECT);
    expect(useBoothToastStore.getState().cycles[DETECT.cycle_id]).toBeDefined();
    const handled = routeWineTopic("demo/wine/booth-bar-recorded/cycle_end", {
      cycle_id: DETECT.cycle_id,
    });
    expect(handled).toBe(true);
    const c = useBoothToastStore.getState().cycles[DETECT.cycle_id];
    expect(c.state).toBe("uploading");
    expect(c.cycleEndAt).not.toBeNull();
  });

  it("cycle_end with stale cycle_id leaves the active cycle alone", () => {
    routeWineTopic("demo/wine/booth-bar-recorded/event", DETECT);
    routeWineTopic("demo/wine/booth-bar-recorded/cycle_end", {
      cycle_id: "stale-id-9999",
    });
    // activeCycleId still points at original cycle; state is still "detected"
    expect(useBoothToastStore.getState().activeCycleId).toBe(DETECT.cycle_id);
    const c = useBoothToastStore.getState().cycles[DETECT.cycle_id];
    expect(c.state).toBe("detected");
  });

  it("trigger topic is claimed but performs no state change", () => {
    const handled = routeWineTopic(
      "demo/wine/booth-bar-recorded/trigger",
      { wine_count: 2 },
    );
    expect(handled).toBe(true);
    expect(useBoothToastStore.getState().activeCycleId).toBeNull();
  });

  it("invalid wine event payload (no cycle_id) is dropped without throwing", () => {
    const handled = routeWineTopic("demo/wine/booth-bar-recorded/event", {});
    expect(handled).toBe(true);
    expect(useBoothToastStore.getState().activeCycleId).toBeNull();
  });

  it("detection topic with matching env appends to detectionRing", () => {
    const handled = routeWineTopic("demo/wine/booth-bar-recorded/detection", {
      camera_id: "booth-bar-recorded",
      captured_at: "2026-05-15T07:00:01Z",
      frame_width: 1280,
      frame_height: 720,
      detections: [
        { label: "wine glass", confidence: 0.81, bbox: [10, 20, 110, 320] },
      ],
    });
    expect(handled).toBe(true);
    const ring = useBoothToastStore.getState().detectionRing;
    expect(ring).toHaveLength(1);
    expect(ring[0].frame_width).toBe(1280);
    expect(ring[0].detections).toHaveLength(1);
  });

  it("detection topic from any env appends to ring (global queue)", () => {
    routeWineTopic("demo/wine/booth-bar-live/detection", {
      camera_id: "booth-bar-live",
      captured_at: "2026-05-15T07:00:01Z",
      frame_width: 1280,
      frame_height: 720,
      detections: [
        { label: "wine glass", confidence: 0.81, bbox: [10, 20, 110, 320] },
      ],
    });
    const ring = useBoothToastStore.getState().detectionRing;
    expect(ring).toHaveLength(1);
    expect(ring[0].__env).toBe("live");
  });

  it("detection with bad frame size is dropped without throwing", () => {
    const handled = routeWineTopic("demo/wine/booth-bar-recorded/detection", {
      camera_id: "booth-bar-recorded",
      captured_at: "2026-05-15T07:00:01Z",
      frame_width: 0,
      frame_height: 0,
      detections: [],
    });
    expect(handled).toBe(true);
    expect(useBoothToastStore.getState().detectionRing).toEqual([]);
  });
});
