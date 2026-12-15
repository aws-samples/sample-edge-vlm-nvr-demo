import { describe, expect, it, beforeEach } from "vitest";
import { useZoneCalibrate } from "../useZoneCalibrate";

describe("useZoneCalibrate", () => {
  beforeEach(() => useZoneCalibrate.getState().reset());

  it("captureFrame stores dataUrl", () => {
    useZoneCalibrate.getState().captureFrame("data:image/jpeg;base64,abc");
    expect(useZoneCalibrate.getState().frameDataUrl).toContain("data:image/jpeg");
  });

  it("setSuggestion stores zones + latency", () => {
    useZoneCalibrate.getState().setSuggestion({
      zones: { zone_aware: { polygon: [[0,0],[1,0],[1,1],[0,1]] } } as never,
      line_pass: { y: 0.5, direction: "horizontal" },
      model_latency_ms: 1234,
    } as never);
    expect(useZoneCalibrate.getState().suggestLatencyMs).toBe(1234);
  });

  it("applyState transitions idle→applying→done", () => {
    useZoneCalibrate.getState().beginApply();
    expect(useZoneCalibrate.getState().applyState).toBe("applying");
    useZoneCalibrate.getState().applyDone("dep-id");
    expect(useZoneCalibrate.getState().applyState).toBe("done");
  });
});
