import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom";
import { CycleProgress } from "../CycleProgress";
import type { ActiveCycle } from "../../../store/useBoothStore";

const mkCycle = (overrides: Partial<ActiveCycle> = {}): ActiveCycle => ({
  id: "1778812806-deadbeef",
  openedAt: Date.now() - 2_000,
  ticks: 0,
  lastMoveAt: null,
  ...overrides,
});

describe("CycleProgress", () => {
  it("renders 0% bar at cycle open", () => {
    render(<CycleProgress cycle={mkCycle({ ticks: 0 })} />);
    const bar = screen.getByTestId("cycle-progress-bar");
    expect(bar).toHaveStyle({ width: "0%" });
  });

  it("renders 60% bar at 3 ticks", () => {
    render(<CycleProgress cycle={mkCycle({ ticks: 3 })} />);
    const bar = screen.getByTestId("cycle-progress-bar");
    expect(bar).toHaveStyle({ width: "60%" });
  });

  it("clamps progress at 100% beyond 5 ticks", () => {
    render(<CycleProgress cycle={mkCycle({ ticks: 9 })} />);
    const bar = screen.getByTestId("cycle-progress-bar");
    expect(bar).toHaveStyle({ width: "100%" });
  });

  it("shows moving indicator when lastMoveAt is recent", () => {
    render(<CycleProgress cycle={mkCycle({ lastMoveAt: Date.now() - 200 })} />);
    expect(screen.getByText(/moving/i)).toBeInTheDocument();
  });

  it("shows idle indicator when lastMoveAt is null", () => {
    render(<CycleProgress cycle={mkCycle({ lastMoveAt: null })} />);
    expect(screen.getByText(/idle/i)).toBeInTheDocument();
  });
});
