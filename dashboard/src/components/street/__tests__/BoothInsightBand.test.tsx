import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { BoothInsightBand } from "../BoothInsightBand";
import { useBoothInsightStore } from "../../../store/useBoothInsightStore";

describe("BoothInsightBand", () => {
  it("renders idle placeholder when scene_label null", () => {
    useBoothInsightStore.getState().reset();
    render(<BoothInsightBand />);
    expect(screen.getByText(/분석 대기/)).toBeInTheDocument();
  });

  it("shows service_state=gap pill in red", () => {
    useBoothInsightStore.getState().applyResponse({
      scene_label: "browsing", engagement_level: "medium",
      service_state: "gap", visitor_count_est: 3,
      staff_visible: false, summary: "", recommendation: "응대 직원 배치 필요",
      highlight: [], evidence: [], anomaly: null,
      capturedAt: "2026-05-18T07:30:00Z", latencyMs: 0,
      lastTrigger: "periodic",
    });
    render(<BoothInsightBand />);
    const pill = screen.getByLabelText(/service-state-gap/i);
    expect(pill).toBeInTheDocument();
  });
});
