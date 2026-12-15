import { describe, expect, it, beforeEach } from "vitest";
import { useBoothInsightStore } from "../useBoothInsightStore";

describe("useBoothInsightStore", () => {
  beforeEach(() => {
    useBoothInsightStore.getState().reset();
  });

  it("applyResponse stores all fields and pushes to history", () => {
    useBoothInsightStore.getState().applyResponse({
      scene_label: "browsing",
      engagement_level: "medium",
      service_state: "gap",
      visitor_count_est: 3,
      staff_visible: false,
      summary: "부스 정면에 2명이 머무르고 직원이 보이지 않습니다.",
      recommendation: "응대 직원 배치 필요",
      highlight: ["부스 앞 2명 머무름"],
      evidence: ["부스 정면 1m, 2명, 약 5초간 안내판 응시"],
      anomaly: null,
      capturedAt: "2026-05-18T07:30:00Z",
      latencyMs: 2300,
      lastTrigger: "periodic",
    });
    const s = useBoothInsightStore.getState();
    expect(s.scene_label).toBe("browsing");
    expect(s.service_state).toBe("gap");
    expect(s.recommendation).toBe("응대 직원 배치 필요");
    expect(s.summary).toContain("부스 정면");
    expect(s.evidence).toHaveLength(1);
    expect(s.history).toHaveLength(1);
  });

  it("history caps at 20 entries", () => {
    for (let i = 0; i < 30; i++) {
      useBoothInsightStore.getState().applyResponse({
        scene_label: "idle",
        engagement_level: "none",
        service_state: "unknown",
        visitor_count_est: 0,
        staff_visible: false,
        summary: "",
        recommendation: "",
        highlight: [],
        evidence: [],
        anomaly: null,
        capturedAt: new Date().toISOString(),
        latencyMs: 0,
        lastTrigger: "periodic",
      });
    }
    expect(useBoothInsightStore.getState().history).toHaveLength(20);
  });

  it("reset clears state", () => {
    useBoothInsightStore.getState().applyResponse({
      scene_label: "engaged",
      engagement_level: "high",
      service_state: "busy",
      visitor_count_est: 5,
      staff_visible: true,
      summary: "",
      recommendation: "",
      highlight: [],
      evidence: [],
      anomaly: null,
      capturedAt: "2026-05-18T07:30:00Z",
      latencyMs: 0,
      lastTrigger: "periodic",
    });
    useBoothInsightStore.getState().reset();
    expect(useBoothInsightStore.getState().scene_label).toBeNull();
  });
});
