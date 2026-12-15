import { describe, it, expect } from "vitest";
import { calcPedestrianTrend } from "../trendHelpers";

type D = { epoch_ms: number; label?: string };

function det(epoch_ms: number, label = "person"): D {
  return { epoch_ms, label };
}

describe("calcPedestrianTrend", () => {
  const now = 1_700_000_000_000;

  it("returns 'flat' when recent and past rates are equal", () => {
    const detections: D[] = [
      // recent 0-60s: 10 points, spaced evenly
      ...Array.from({ length: 10 }, (_, i) => det(now - i * 6_000)),
      // past 60-300s: 40 points (rate 10 / 60s = same as recent)
      ...Array.from({ length: 40 }, (_, i) => det(now - 60_000 - i * 6_000)),
    ];
    expect(calcPedestrianTrend(detections, now)).toBe("flat");
  });

  it("returns 'up' when recent rate exceeds past by >= 15%", () => {
    const detections: D[] = [
      // recent 0-60s: 40 person (rate 40/60 = 0.67/s)
      ...Array.from({ length: 40 }, (_, i) => det(now - i * 1_500)),
      // past 60-300s: 48 person over 240s (rate 0.2/s) → +235% recent
      ...Array.from({ length: 48 }, (_, i) => det(now - 60_000 - i * 5_000)),
    ];
    expect(calcPedestrianTrend(detections, now)).toBe("up");
  });

  it("returns 'down' when recent rate below past by >= 15%", () => {
    const detections: D[] = [
      // recent 0-60s: 5 person (rate 5/60 = 0.083/s)
      ...Array.from({ length: 5 }, (_, i) => det(now - i * 12_000)),
      // past 60-300s: 60 person over 240s (rate 0.25/s) → -67% recent
      ...Array.from({ length: 60 }, (_, i) => det(now - 60_000 - i * 4_000)),
    ];
    expect(calcPedestrianTrend(detections, now)).toBe("down");
  });

  it("returns null when past window has no data (cannot compute)", () => {
    const detections: D[] = [
      ...Array.from({ length: 5 }, (_, i) => det(now - i * 10_000)),
    ];
    expect(calcPedestrianTrend(detections, now)).toBeNull();
  });

  it("ignores non-person detections", () => {
    const detections: D[] = [
      det(now - 5_000, "car"),
      det(now - 10_000, "bus"),
      // no person entries in recent
      ...Array.from({ length: 20 }, (_, i) => det(now - 60_000 - i * 6_000)),
    ];
    // recent person rate = 0, past > 0 → down
    expect(calcPedestrianTrend(detections, now)).toBe("down");
  });
});
