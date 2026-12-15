import { describe, it, expect } from "vitest";
import { applyPending, resolveTs, type Timestamped } from "../videoSyncHelpers";

const mk = (ts_ms: number): Timestamped & { v: number } => ({ ts_ms, v: ts_ms });

describe("applyPending — synced mode", () => {
  it("moves items with ts_ms ≤ clock to applied (oldest first)", () => {
    const pending = [mk(300), mk(100), mk(200)];
    const { nextPending, drained } = applyPending(pending, 200, "synced");
    expect(drained.map((x) => x.ts_ms)).toEqual([100, 200]);
    expect(nextPending.map((x) => x.ts_ms)).toEqual([300]);
  });

  it("drops items older than clock - 30s", () => {
    const pending = [mk(100), mk(5_000), mk(40_000)];
    const { nextPending, drained, dropped } = applyPending(pending, 40_000, "synced");
    expect(dropped.map((x) => x.ts_ms)).toEqual([100, 5_000]);
    expect(drained.map((x) => x.ts_ms)).toEqual([40_000]);
    expect(nextPending).toEqual([]);
  });

  it("keeps items with ts_ms > clock in pending", () => {
    const pending = [mk(300), mk(400)];
    const { nextPending, drained } = applyPending(pending, 200, "synced");
    expect(drained).toEqual([]);
    expect(nextPending).toHaveLength(2);
  });
});

describe("applyPending — live mode", () => {
  it("drains all pending regardless of clock", () => {
    const pending = [mk(300), mk(100), mk(200)];
    const { nextPending, drained } = applyPending(pending, null, "live");
    expect(drained).toHaveLength(3);
    expect(nextPending).toEqual([]);
  });

  it("drains all even when clock is null", () => {
    const pending = [mk(1), mk(2)];
    const { nextPending, drained } = applyPending(pending, null, "live");
    expect(drained).toHaveLength(2);
    expect(nextPending).toEqual([]);
  });
});

describe("resolveTs", () => {
  it("parses ISO8601 capturedAt", () => {
    expect(
      resolveTs(
        "2026-05-06T12:34:56Z",
        undefined,
        Date.parse("2026-05-06T12:34:56Z"),
      ),
    ).toBe(Date.parse("2026-05-06T12:34:56Z"));
  });
  it("falls back to explicit ts when capturedAt missing", () => {
    expect(resolveTs(undefined, 9_999, 9_999)).toBe(9_999);
  });
  it("falls back to now when both missing", () => {
    expect(resolveTs(undefined, undefined, 1_000_000)).toBe(1_000_000);
  });
  it("falls back to now when capturedAt unparseable", () => {
    expect(resolveTs("not-a-date", undefined, 1_000_000)).toBe(1_000_000);
  });
  it("falls back to now when ts skewed >60s from now", () => {
    expect(resolveTs(undefined, 1_000_000 - 120_000, 1_000_000)).toBe(1_000_000);
  });
});
