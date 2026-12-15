import { describe, it, expect } from "vitest";
import {
  TRAFFIC_ANALYSIS_TOPIC_FILTER,
  parseTrafficAnalysisCameraId,
  SUBSCRIBE_TOPICS,
} from "../topics";

describe("parseTrafficAnalysisCameraId", () => {
  it("extracts camera id from a valid traffic_analysis topic", () => {
    expect(
      parseTrafficAnalysisCameraId(
        "demo/nvr/demo-nvr-test-01/traffic_analysis",
      ),
    ).toBe("demo-nvr-test-01");
  });

  it("returns null for a sibling nvr topic that is not traffic_analysis", () => {
    expect(
      parseTrafficAnalysisCameraId("demo/nvr/demo-nvr-test-01/event"),
    ).toBeNull();
    expect(
      parseTrafficAnalysisCameraId("demo/nvr/demo-nvr-test-01/result"),
    ).toBeNull();
  });

  it("returns null for malformed topics", () => {
    expect(parseTrafficAnalysisCameraId("demo/nvr/foo")).toBeNull();
    expect(parseTrafficAnalysisCameraId("foo/bar/baz/qux")).toBeNull();
    expect(parseTrafficAnalysisCameraId("")).toBeNull();
  });
});

describe("SUBSCRIBE_TOPICS", () => {
  it("includes the traffic_analysis filter", () => {
    expect(SUBSCRIBE_TOPICS).toContain(TRAFFIC_ANALYSIS_TOPIC_FILTER);
  });
});
