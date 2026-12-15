import { describe, it, expect, beforeEach } from "vitest";
import { selectBoothViewMode, useBoothStore } from "../useBoothStore";
import type {
  ClipSession,
  GuideCardPayload,
  StaffNotification,
  WineDetectionFrame,
} from "../../types/booth";

const A_GUIDE: GuideCardPayload = {
  display_id: "g1",
  captured_at: "2026-05-14T07:00:00Z",
  situation: "비교 중",
  behavior: "12초 망설임",
  estimate: "도움 필요",
  action: "직원 안내",
  urgency: "medium",
  confidence: 0.84,
  fallback: false,
};

const A_STAFF: StaffNotification = {
  alert_id: "a1",
  captured_at: "2026-05-14T07:00:00Z",
  location: "와인 코너 (BarCam)",
  summary: "비교 망설임 (12s)",
  ai_recommendation: "차이 안내",
  urgency: "medium",
  actions_offered: ["respond_now", "snooze", "ignore"],
};

const makeFrame = (
  capturedAt: string,
  detections: WineDetectionFrame["detections"] = [
    { label: "bottle", confidence: 0.8, bbox: [0, 0, 1, 1] },
  ],
): WineDetectionFrame => ({
  camera_id: "booth-bar-recorded",
  captured_at: capturedAt,
  frame_width: 1280,
  frame_height: 720,
  detections,
});

describe("useBoothStore wine extension", () => {
  beforeEach(() => {
    useBoothStore.getState().clear();
    useBoothStore.getState().setBoothEnv(null);
  });

  it("default panelMode is 'reasoning'", () => {
    expect(useBoothStore.getState().panelMode).toBe("reasoning");
  });

  it("setStaffNotification appends and switches panelMode to 'staff'", () => {
    useBoothStore.getState().setStaffNotification(A_STAFF);
    const s = useBoothStore.getState();
    expect(s.staffNotifications).toHaveLength(1);
    expect(s.staffNotifications[0].alert_id).toBe("a1");
    expect(s.panelMode).toBe("staff");
  });

  it("setPanelMode allows manual toggle back", () => {
    useBoothStore.getState().setStaffNotification(A_STAFF);
    expect(useBoothStore.getState().panelMode).toBe("staff");
    useBoothStore.getState().setPanelMode("reasoning");
    expect(useBoothStore.getState().panelMode).toBe("reasoning");
  });

  it("clear() resets panelMode + staffNotifications + guideCard + currentCycle", () => {
    useBoothStore.getState().setGuideCard(A_GUIDE);
    useBoothStore.getState().setStaffNotification(A_STAFF);
    useBoothStore.getState().openCycle({
      cycle_id: "tmp-cycle-1",
      camera_id: "booth-bar-recorded",
      detected_at: "2026-05-14T07:00:00Z",
      wine_count: 2,
      move_details: [],
    });
    useBoothStore.getState().clear();
    const s = useBoothStore.getState();
    expect(s.guideCard).toBeNull();
    expect(s.staffNotifications).toEqual([]);
    expect(s.panelMode).toBe("reasoning");
    expect(s.currentCycle).toBeNull();
  });

  it("multiple staff_notifications accumulate (newest first)", () => {
    useBoothStore.getState().setStaffNotification(A_STAFF);
    useBoothStore.getState().setStaffNotification({
      ...A_STAFF,
      alert_id: "a2",
      captured_at: "2026-05-14T07:01:00Z",
    });
    const s = useBoothStore.getState();
    expect(s.staffNotifications).toHaveLength(2);
    expect(s.staffNotifications[0].alert_id).toBe("a2"); // newest first
  });

  it("setBoothEnv stores the env", () => {
    useBoothStore.getState().setBoothEnv("live");
    expect(useBoothStore.getState().boothEnv).toBe("live");
    useBoothStore.getState().setBoothEnv("recorded");
    expect(useBoothStore.getState().boothEnv).toBe("recorded");
  });

  it("clear() does NOT reset boothEnv (it's structural)", () => {
    useBoothStore.getState().setBoothEnv("recorded");
    useBoothStore.getState().setGuideCard(A_GUIDE);
    useBoothStore.getState().clear();
    expect(useBoothStore.getState().boothEnv).toBe("recorded");
    expect(useBoothStore.getState().guideCard).toBeNull();
  });

  it("pushDetection appends to detectionBuffer", () => {
    useBoothStore.getState().pushDetection(
      makeFrame(new Date().toISOString(), [
        { label: "wine glass", confidence: 0.81, bbox: [10, 20, 110, 320] },
        { label: "bottle", confidence: 0.72, bbox: [200, 30, 280, 360] },
      ]),
    );
    const buf = useBoothStore.getState().detectionBuffer;
    expect(buf).toHaveLength(1);
    expect(buf[0].detections).toHaveLength(2);
  });

  it("pushDetection appends and prunes >30s old", () => {
    const oldFrame = makeFrame(
      new Date(Date.now() - 60_000).toISOString(), // 60s ago — outside window
    );
    const recentFrame = makeFrame(new Date().toISOString());
    useBoothStore.getState().pushDetection(oldFrame);
    useBoothStore.getState().pushDetection(recentFrame);
    const buf = useBoothStore.getState().detectionBuffer;
    expect(buf).toHaveLength(1);
    expect(buf[0].captured_at).toBe(recentFrame.captured_at);
  });

  it("setClipSession independent of guideCard", () => {
    const s: ClipSession = {
      url: "https://x/m3u8",
      start: "2026-05-14T07:00:00Z",
      end: "2026-05-14T07:00:10Z",
      requestedAt: Date.now(),
    };
    useBoothStore.getState().setClipSession(s);
    expect(useBoothStore.getState().clipSession).toEqual(s);
    expect(useBoothStore.getState().guideCard).toBeNull(); // unchanged
  });

  it("clear() resets clipSession and detectionBuffer", () => {
    useBoothStore.getState().setClipSession({
      url: "x",
      start: "2026-05-14T07:00:00Z",
      end: "2026-05-14T07:00:10Z",
      requestedAt: 0,
    });
    useBoothStore.getState().pushDetection(makeFrame(new Date().toISOString()));
    useBoothStore.getState().clear();
    expect(useBoothStore.getState().clipSession).toBeNull();
    expect(useBoothStore.getState().detectionBuffer).toEqual([]);
  });

  it("selectBoothViewMode returns 'idle' when nothing active", () => {
    expect(selectBoothViewMode(useBoothStore.getState())).toBe("idle");
  });

  it("selectBoothViewMode returns 'analyzing' when cycle is active but no guideCard", () => {
    useBoothStore.getState().openCycle({
      cycle_id: "c1",
      camera_id: "booth-bar-recorded",
      detected_at: new Date().toISOString(),
      wine_count: 2,
      move_details: [],
    });
    expect(selectBoothViewMode(useBoothStore.getState())).toBe("analyzing");
  });

  it("selectBoothViewMode returns 'clip' when clipSession is set", () => {
    useBoothStore.getState().setClipSession({
      url: "x",
      start: "s",
      end: "e",
      requestedAt: 0,
    });
    expect(selectBoothViewMode(useBoothStore.getState())).toBe("clip");
  });

  it("selectBoothViewMode 'clip' wins over a low-confidence guideCard", () => {
    useBoothStore.getState().setGuideCard({
      ...A_GUIDE,
      urgency: "low",
      confidence: 0.1,
      fallback: false,
    });
    useBoothStore.getState().setClipSession({
      url: "x",
      start: "s",
      end: "e",
      requestedAt: 0,
    });
    expect(selectBoothViewMode(useBoothStore.getState())).toBe("clip");
  });

  it("selectBoothViewMode returns 'low_engagement' for low urgency + low confidence + no fallback", () => {
    useBoothStore.getState().setGuideCard({
      ...A_GUIDE,
      urgency: "low",
      confidence: 0.1,
      fallback: false,
    });
    expect(selectBoothViewMode(useBoothStore.getState())).toBe(
      "low_engagement",
    );
  });

  it("selectBoothViewMode does NOT return 'low_engagement' when fallback=true", () => {
    useBoothStore.getState().setGuideCard({
      ...A_GUIDE,
      urgency: "low",
      confidence: 0.1,
      fallback: true,
    });
    // fallback=true ⇒ guide card is a graceful blank, treat as 'idle' (cycle
    // has been cleared by the time fallback lands in normal flow).
    expect(selectBoothViewMode(useBoothStore.getState())).toBe("idle");
  });
});
