import { describe, it, expect } from "vitest";
import { getStreamName, getSignalingChannel, getCommandTopic, envFromThing, thingFromEnv } from "../topology";

describe("topology helpers", () => {
  it("getStreamName builds demo-<role>-<env>", () => {
    expect(getStreamName("nvr-live", "street")).toBe("demo-street-live");
    expect(getStreamName("nvr-recorded", "booth")).toBe("demo-booth-bar-recorded");
  });

  it("getSignalingChannel uses thing prefix", () => {
    expect(getSignalingChannel("nvr-live", "street")).toBe("nvr-live-street-signaling");
    expect(getSignalingChannel("nvr-recorded", "booth")).toBe("nvr-recorded-booth-signaling");
  });

  it("getCommandTopic builds demo/<thing>/cmd/<kind>", () => {
    expect(getCommandTopic("nvr-live", "narrate")).toBe("demo/nvr-live/cmd/narrate");
    expect(getCommandTopic("nvr-recorded", "rtsp_reload")).toBe("demo/nvr-recorded/cmd/rtsp_reload");
  });

  it("envFromThing extracts env suffix", () => {
    expect(envFromThing("nvr-live")).toBe("live");
    expect(envFromThing("nvr-recorded")).toBe("recorded");
  });

  it("thingFromEnv constructs thing name", () => {
    expect(thingFromEnv("live")).toBe("nvr-live");
    expect(thingFromEnv("recorded")).toBe("nvr-recorded");
  });
});
