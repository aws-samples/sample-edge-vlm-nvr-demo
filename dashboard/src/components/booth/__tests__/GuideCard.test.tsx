import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom";
import { GuideCard } from "../GuideCard";
import type { GuideCardPayload } from "../../../types/booth";

const base: GuideCardPayload = {
  display_id: "d1",
  captured_at: "2026-05-14T07:00:00Z",
  situation: "두 와인 비교",
  behavior: "들었다 놨다",
  estimate: "결정 망설임",
  action: "직원 안내 권장",
  urgency: "medium",
  confidence: 0.84,
  fallback: false,
};

describe("GuideCard low-engagement tone", () => {
  it("does not show 저관여 badge when still_moving omitted", () => {
    render(<GuideCard card={base} />);
    expect(screen.queryByTestId("low-engagement-badge")).toBeNull();
  });

  it("does not show 저관여 badge when still_moving=true", () => {
    render(<GuideCard card={{ ...base, still_moving: true }} />);
    expect(screen.queryByTestId("low-engagement-badge")).toBeNull();
  });

  it("shows 저관여 badge when still_moving=false", () => {
    render(<GuideCard card={{ ...base, still_moving: false }} />);
    expect(screen.getByTestId("low-engagement-badge")).toBeInTheDocument();
  });
});

describe("GuideCard wine chip + engagement funnel", () => {
  it("renders wine chip with name + seal/label colours when picked_wine_meta present", () => {
    render(
      <GuideCard
        card={{
          ...base,
          picked_wine: "C",
          engagement: "compare",
          picked_wine_meta: {
            code: "C",
            name: "Voerzio Barolo 2021",
            seal_color: "빨강색",
            label_color: "베이지 아트",
          },
        }}
      />,
    );
    const chip = screen.getByTestId("picked-wine-chip");
    expect(chip).toHaveTextContent("Voerzio Barolo 2021");
    expect(chip).toHaveTextContent("실링 빨강색");
    expect(chip).toHaveTextContent("SKU C");
  });

  it("highlights the current engagement phase in the funnel", () => {
    render(
      <GuideCard
        card={{
          ...base,
          picked_wine: "A",
          engagement: "hesitate",
          urgency: "high",
        }}
      />,
    );
    const funnel = screen.getByTestId("engagement-funnel");
    const cells = funnel.querySelectorAll("[data-phase]");
    expect(cells.length).toBe(5);
    const current = funnel.querySelector('[data-state="current"]');
    expect(current?.getAttribute("data-phase")).toBe("hesitate");
    // approach/inspect/compare are past, decide is future
    expect(
      funnel.querySelector('[data-phase="approach"]')?.getAttribute("data-state"),
    ).toBe("past");
    expect(
      funnel.querySelector('[data-phase="decide"]')?.getAttribute("data-state"),
    ).toBe("future");
  });

  it("renders 단순 통과 line for picked_wine=none", () => {
    render(
      <GuideCard
        card={{ ...base, picked_wine: "none", engagement: "leave" }}
      />,
    );
    expect(screen.queryByTestId("picked-wine-chip")).toBeNull();
    expect(screen.getByTestId("engagement-leave")).toBeInTheDocument();
  });

  it("warns when picked_wine=unknown (실링 색 미확인)", () => {
    render(
      <GuideCard
        card={{ ...base, picked_wine: "unknown", engagement: "inspect" }}
      />,
    );
    expect(screen.queryByTestId("picked-wine-chip")).toBeNull();
    expect(screen.getByText(/실링 색 미확인/)).toBeInTheDocument();
  });
});
