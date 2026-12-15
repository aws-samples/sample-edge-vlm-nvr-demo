import { describe, it, expect, beforeEach, vi } from "vitest";
import { routeThingTopic } from "../MqttProvider";
import { useBoothStore } from "../../store/useBoothStore";
import { useBoothToastStore } from "../../store/useBoothToastStore";
import { useActiveContextStore } from "../../store/useActiveContextStore";

vi.mock("sonner", () => ({
  toast: {
    info: vi.fn(), loading: vi.fn(), success: vi.fn(), dismiss: vi.fn(),
  },
}));

vi.mock("../../api/cameras", () => ({
  getHlsClipSession: vi.fn(async () => ({
    stream_name: "x", mode: "ON_DEMAND" as const,
    url: "https://example/clip.m3u8",
    expires_in_seconds: 1, issued_at: 0,
  })),
}));

const GUIDE = {
  display_id: "card-1",
  captured_at: "2026-05-18T01:24:16Z",
  situation: "고객이 와인을 고르고 있습니다.",
  behavior: "고객은 와인을 들고 놓는 행동을 반복하고 있습니다.",
  estimate: "고객은 결정 도움이 필요합니다.",
  action: "직원이 고객에게 도움을 제공해야 합니다.",
  urgency: "medium" as const,
  confidence: 0.8,
  fallback: false,
};

const TIMELINE = {
  events: [
    { tool: "detect", at_ms: 0, result: { cycle_id: "card-1" } },
    { tool: "analyze", at_ms: 1000, result: { urgency: "medium" } },
  ],
};

const STAFF = {
  alert_id: "alert-1",
  captured_at: "2026-05-18T01:24:16Z",
  location: "와인 코너 (BarCam)",
  summary: "고객은 결정 도움이 필요합니다.",
  ai_recommendation: "직원이 고객에게 도움을 제공해야 합니다.",
  urgency: "medium" as const,
  actions_offered: ["respond_now", "snooze", "ignore"],
};

describe("routeThingTopic — booth_wine_agent output routing (post dual-emit drop)", () => {
  beforeEach(() => {
    useBoothStore.getState().clear();
    useBoothStore.getState().setBoothEnv("recorded");
    useBoothToastStore.setState({
      cycles: {}, activeCycleId: null, modalCycleId: null, detectionRing: [],
    });
    useActiveContextStore.getState().set({
      thing: "nvr-recorded",
      role: "booth",
    });
  });

  it("guide_card on demo/nvr-recorded/booth/guide_card updates the new store", () => {
    const handled = routeThingTopic(
      "demo/nvr-recorded/booth/guide_card",
      GUIDE,
    );
    expect(handled).toBe(true);
    const c = useBoothToastStore.getState().cycles["card-1"];
    expect(c).toBeDefined();
    expect(c.guide_card?.display_id).toBe("card-1");
    expect(c.state).toBe("ready");
    // legacy store untouched
    expect(useBoothStore.getState().guideCard).toBeNull();
  });

  it("agent_timeline on demo/nvr-recorded/booth/agent_timeline appends a step to the active cycle", () => {
    // Bootstrap an active cycle first so applyAgentTimelineStep has somewhere to land.
    useBoothToastStore.getState().applyEvent("recorded", {
      cycle_id: "card-1",
      camera_id: "booth-bar-recorded",
      detected_at: "2026-05-18T01:24:00Z",
      wine_count: 1,
      move_details: [],
    });
    const handled = routeThingTopic(
      "demo/nvr-recorded/booth/agent_timeline",
      TIMELINE,
    );
    expect(handled).toBe(true);
    const c = useBoothToastStore.getState().cycles["card-1"];
    expect(c).toBeDefined();
    // Only the LAST event of the timeline payload is applied (per provider logic).
    expect(c.agent_timeline.length).toBeGreaterThanOrEqual(1);
    // legacy store untouched
    expect(useBoothStore.getState().timeline).toEqual([]);
  });

  it("staff_notification on demo/nvr-recorded/booth/staff_notification updates the legacy alert (kept by design)", () => {
    const handled = routeThingTopic(
      "demo/nvr-recorded/booth/staff_notification",
      STAFF,
    );
    expect(handled).toBe(true);
    expect(useBoothStore.getState().staffNotifications[0]?.alert_id).toBe(
      "alert-1",
    );
  });

  it("guide_card on either env routes to the new store (global per spec §3.4)", () => {
    useActiveContextStore.getState().set({
      thing: "nvr-live",
      role: "booth",
    });
    const handled = routeThingTopic(
      "demo/nvr-live/booth/guide_card",
      GUIDE,
    );
    expect(handled).toBe(true);
    const c = useBoothToastStore.getState().cycles["card-1"];
    expect(c).toBeDefined();
    expect(c.env).toBe("live");
  });
});
