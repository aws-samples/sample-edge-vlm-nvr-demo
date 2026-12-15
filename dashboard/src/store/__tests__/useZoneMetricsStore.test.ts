import { describe, expect, it, beforeEach } from "vitest";
import { useZoneMetricsStore } from "../useZoneMetricsStore";

const sampleSnap = {
  ts: "2026-05-18T07:30:00Z",
  window_secs: 60,
  zones: {
    zone_aware:    { current: 7, passed_through_60s: 15, avg_dwell_s: 1.8 },
    zone_approach: { current: 2, entered_60s: 3,  avg_dwell_s: 12.4 },
    zone_engage:   { current: 1, entered_60s: 1,  avg_dwell_s: 22.0 },
  },
  line_pass: { l2r_60s: 9, r2l_60s: 6, total_60s: 15 },
  engagement_rate_60s: 0.20,
  median_dwell_approach_s: 11.0,
  peak_concurrent_60s: 9,
};

describe("useZoneMetricsStore", () => {
  beforeEach(() => useZoneMetricsStore.getState().reset());

  it("apply merges snapshot fields", () => {
    useZoneMetricsStore.getState().apply(sampleSnap);
    const s = useZoneMetricsStore.getState();
    expect(s.zones.zone_aware.current).toBe(7);
    expect(s.engagement_rate_60s).toBe(0.20);
    expect(s.line_pass.total_60s).toBe(15);
  });

  it("engagementSparkline ring caps at 12", () => {
    for (let i = 0; i < 20; i++) {
      useZoneMetricsStore.getState().apply({
        ...sampleSnap,
        engagement_rate_60s: i / 20,
      });
    }
    const s = useZoneMetricsStore.getState();
    expect(s.engagementSparkline.length).toBeLessThanOrEqual(12);
  });
});
