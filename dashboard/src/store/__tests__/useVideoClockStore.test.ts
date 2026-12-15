import { describe, it, expect, beforeEach } from "vitest";
import { useVideoClockStore } from "../useVideoClockStore";

describe("useVideoClockStore", () => {
  beforeEach(() => {
    useVideoClockStore.getState().reset();
  });

  it("starts in live mode with null clock", () => {
    const s = useVideoClockStore.getState();
    expect(s.mode).toBe("live");
    expect(s.wallclockMs).toBe(null);
  });

  it("setFromFrag: wallclockMs = programDateTime + (currentTime - fragStart) * 1000", () => {
    const pdt = 1_700_000_000_000;
    useVideoClockStore.getState().setFromFrag(pdt, 10, 12.5);
    const s = useVideoClockStore.getState();
    expect(s.mode).toBe("synced");
    expect(s.wallclockMs).toBe(pdt + 2_500);
  });

  it("setLive() reverts to live mode and clears clock", () => {
    useVideoClockStore.getState().setFromFrag(1_700_000_000_000, 0, 0);
    useVideoClockStore.getState().setLive();
    const s = useVideoClockStore.getState();
    expect(s.mode).toBe("live");
    expect(s.wallclockMs).toBe(null);
  });

  it("setFromFrag rejects NaN / undefined programDateTime", () => {
    useVideoClockStore.getState().setFromFrag(NaN, 0, 0);
    expect(useVideoClockStore.getState().mode).toBe("live");
  });

  it("computes delaySec from wallclock and now", () => {
    const now = Date.now();
    useVideoClockStore.getState().setFromFrag(now - 8_000, 0, 0);
    const s = useVideoClockStore.getState();
    expect(s.delaySec).toBeGreaterThanOrEqual(7);
    expect(s.delaySec).toBeLessThanOrEqual(9);
  });
});
