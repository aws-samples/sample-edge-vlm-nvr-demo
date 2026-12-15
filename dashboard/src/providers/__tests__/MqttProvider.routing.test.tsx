import { describe, it, expect } from "vitest";
import { matchesActiveContext } from "../MqttProvider";

describe("matchesActiveContext", () => {
  it("matches topic with thing+role pair", () => {
    expect(matchesActiveContext("demo/nvr-live/street/result", { thing: "nvr-live", role: "street" })).toBe(true);
  });

  it("rejects different thing", () => {
    expect(matchesActiveContext("demo/nvr-recorded/street/result", { thing: "nvr-live", role: "street" })).toBe(false);
  });

  it("rejects different role", () => {
    expect(matchesActiveContext("demo/nvr-live/booth/result", { thing: "nvr-live", role: "street" })).toBe(false);
  });

  it("rejects when context is null", () => {
    expect(matchesActiveContext("demo/nvr-live/street/result", { thing: null, role: null })).toBe(false);
  });
});
