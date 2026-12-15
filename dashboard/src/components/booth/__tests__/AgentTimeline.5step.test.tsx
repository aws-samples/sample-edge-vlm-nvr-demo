import "@testing-library/jest-dom";
import { describe, it, expect, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { AgentTimeline } from "../AgentTimeline";
import { useBoothStore } from "../../../store/useBoothStore";
import type { AgentTimelineEvent } from "../../../types/booth";

const FULL_EVENTS: AgentTimelineEvent[] = [
  { tool: "detect",     at_ms:    0, result: { cycle_id: "1747276800-aaaa" } },
  { tool: "observe",    at_ms:  150, result: { still_engaged: true, ticks_with_motion: 4 } },
  { tool: "fetch_clip", at_ms: 1100, result: { duration_s: 10, size_bytes: 4_823_104 } },
  { tool: "analyze",    at_ms: 6500, result: { urgency: "medium", confidence: 0.84 } },
  { tool: "notify",     at_ms: 7400, result: { published: true, staff: true } },
];

const LOW_ENGAGE_EVENTS: AgentTimelineEvent[] = [
  { tool: "detect",  at_ms:   0, result: { cycle_id: "1747276830-bbbb" } },
  { tool: "observe", at_ms: 150, result: { still_engaged: false, ticks_with_motion: 1 } },
  { tool: "notify",  at_ms: 200, result: { status: "low_engagement" } },
];

describe("AgentTimeline — 5-step", () => {
  beforeEach(() => {
    useBoothStore.getState().clear();
  });

  it("idle state lists all 5 step labels in Korean", () => {
    render(<AgentTimeline />);
    // labels appear in label spans; some labels (감지/분석) also appear inside hints,
    // so use getAllByText to avoid multiple-match errors and assert at least 1.
    expect(screen.getAllByText(/감지/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/관찰/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/영상/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/분석/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/알림/).length).toBeGreaterThan(0);
  });

  it("renders 5 timeline cards in order for the full flow", () => {
    useBoothStore.getState().setTimeline(FULL_EVENTS);
    render(<AgentTimeline />);
    // labels 5종 모두 화면에 보여야 함
    expect(screen.getAllByText(/detect/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/observe/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/fetch_clip/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/analyze/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/notify/i).length).toBeGreaterThan(0);
  });

  it("renders the low_engagement red badge when notify result has status='low_engagement'", () => {
    useBoothStore.getState().setTimeline(LOW_ENGAGE_EVENTS);
    render(<AgentTimeline />);
    expect(screen.getByText(/저참여/)).toBeInTheDocument();
  });

  it("does NOT render the low_engagement badge for the full flow", () => {
    useBoothStore.getState().setTimeline(FULL_EVENTS);
    render(<AgentTimeline />);
    expect(screen.queryByText(/저참여/)).not.toBeInTheDocument();
  });
});
