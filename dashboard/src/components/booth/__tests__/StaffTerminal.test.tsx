import { describe, it, expect, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom";
import { StaffTerminal } from "../StaffTerminal";
import { useBoothStore } from "../../../store/useBoothStore";
import type { StaffNotification } from "../../../types/booth";

const N1: StaffNotification = {
  alert_id: "a1",
  captured_at: "2026-05-14T07:00:00Z",
  location: "와인 코너 (BarCam)",
  summary: "비교 망설임 (12s)",
  ai_recommendation: "두 와인의 차이를 안내하면 도움될 수 있습니다.",
  urgency: "medium",
  actions_offered: ["respond_now", "snooze", "ignore"],
};

describe("StaffTerminal", () => {
  beforeEach(() => {
    useBoothStore.getState().clear();
  });

  it("renders empty state when no notifications", () => {
    render(<StaffTerminal />);
    expect(screen.getByText(/대기 중/i)).toBeInTheDocument();
  });

  it("renders the latest notification with location, summary, recommendation", () => {
    useBoothStore.getState().setStaffNotification(N1);
    render(<StaffTerminal />);
    expect(screen.getAllByText("와인 코너 (BarCam)")[0]).toBeInTheDocument();
    expect(screen.getAllByText(/비교 망설임/)[0]).toBeInTheDocument();
    expect(
      screen.getByText(/두 와인의 차이를 안내/),
    ).toBeInTheDocument();
  });

  it("renders action buttons for each offered action", () => {
    useBoothStore.getState().setStaffNotification(N1);
    render(<StaffTerminal />);
    expect(screen.getByRole("button", { name: /응대하러 가기/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /잠시 후/ })).toBeInTheDocument();
  });

  it("shows older notifications in a history list", () => {
    useBoothStore.getState().setStaffNotification(N1);
    useBoothStore.getState().setStaffNotification({
      ...N1,
      alert_id: "a2",
      captured_at: "2026-05-14T07:01:00Z",
      summary: "결정 직전 (5s)",
    });
    render(<StaffTerminal />);
    // Most-recent (a2) is the active card; a1's summary appears in the list
    expect(screen.getByText(/결정 직전/)).toBeInTheDocument();
    expect(screen.getByText(/비교 망설임/)).toBeInTheDocument();
  });
});
