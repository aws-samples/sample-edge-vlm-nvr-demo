import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ZoneSuggestOverlay } from "../ZoneSuggestOverlay";
import { useZoneCalibrate } from "../../../store/useZoneCalibrate";

describe("ZoneSuggestOverlay", () => {
  it("renders 3 polygons after setSuggestion", () => {
    useZoneCalibrate.getState().reset();
    useZoneCalibrate.getState().setSuggestion({
      zones: {
        zone_aware:    { polygon: [[0,0.55],[1,0.55],[1,1],[0,1]] },
        zone_approach: { polygon: [[0.2,0.3],[0.8,0.3],[0.9,0.55],[0.1,0.55]] },
        zone_engage:   { polygon: [[0.3,0.1],[0.7,0.1],[0.78,0.3],[0.22,0.3]] },
      } as never,
      line_pass: { y: 0.55, direction: "horizontal" },
      model: "anthropic.claude-sonnet-4-6",
      model_latency_ms: 1234,
    });
    const { container } = render(<ZoneSuggestOverlay />);
    expect(container.querySelectorAll("polygon")).toHaveLength(3);
    expect(container.querySelectorAll("line")).toHaveLength(1);
  });
});
