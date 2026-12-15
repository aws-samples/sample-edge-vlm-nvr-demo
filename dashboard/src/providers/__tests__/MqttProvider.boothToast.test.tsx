import { describe, it, expect, beforeEach, vi } from "vitest";
import { routeThingTopic, routeWineTopic } from "../MqttProvider";
import { useBoothToastStore } from "../../store/useBoothToastStore";
import { useBoothStore } from "../../store/useBoothStore";
import { useActiveContextStore } from "../../store/useActiveContextStore";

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

beforeEach(() => {
  vi.clearAllMocks();
  useBoothToastStore.setState({
    cycles: {}, activeCycleId: null, modalCycleId: null, detectionRing: [],
  });
  useBoothStore.getState().setBoothEnv("live");
  useBoothStore.getState().clear();
  useActiveContextStore.getState().set({ thing: "nvr-live", role: "booth" });
});

describe("MqttProvider — booth routing (post dual-emit drop)", () => {
  it("wine event topic feeds new store ONLY (legacy untouched)", () => {
    routeWineTopic("demo/wine/booth-bar-live/event", {
      cycle_id: "c1", camera_id: "x", detected_at: "2026-01-01T00:00:00Z",
      wine_count: 1, move_details: [],
    });
    expect(useBoothToastStore.getState().cycles["c1"]).toBeDefined();
    expect(useBoothStore.getState().currentCycle).toBeNull();
  });

  it("guide_card on thing-namespace feeds new store ONLY", () => {
    useBoothToastStore.getState().applyEvent("live", {
      cycle_id: "c2", camera_id: "x", detected_at: "2026-01-01T00:00:00Z",
      wine_count: 1, move_details: [],
    });
    routeThingTopic("demo/nvr-live/booth/guide_card", {
      display_id: "c2", captured_at: "2026-01-01T00:00:05Z",
      situation: "x", behavior: "y", estimate: "z",
      action: "do", urgency: "low", confidence: 0.9, fallback: false,
    });
    expect(useBoothToastStore.getState().cycles["c2"].state).toBe("ready");
    expect(useBoothStore.getState().guideCard).toBeNull();
  });
});
