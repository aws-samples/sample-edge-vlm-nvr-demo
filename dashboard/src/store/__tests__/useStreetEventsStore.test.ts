import { describe, it, expect, beforeEach, vi } from "vitest";
import { useStreetEventsStore } from "../useStreetEventsStore";

const NOW = 2_000_000_000_000; // 2033
let dateNowSpy: ReturnType<typeof vi.spyOn>;

describe("useStreetEventsStore (2-layer)", () => {
  beforeEach(() => {
    dateNowSpy = vi.spyOn(Date, "now").mockReturnValue(NOW);
    useStreetEventsStore.getState().reset();
  });

  it("push with capturedAt resolves ts_ms from ISO", () => {
    const iso = "2033-05-18T03:33:20.000Z";
    const expected = Date.parse(iso);
    dateNowSpy.mockReturnValue(expected); // skew 0
    useStreetEventsStore.getState().push({
      kind: "event", label: "x", detail: "d", capturedAt: iso,
    });
    // live mode (default) → applied head 에 바로
    const s = useStreetEventsStore.getState();
    expect(s.applied).toHaveLength(1);
    expect(s.applied[0].ts).toBe(expected);
  });

  it("live mode: push goes straight to applied head", () => {
    const st = useStreetEventsStore.getState();
    st.push({ kind: "event", label: "a", detail: "" });
    st.push({ kind: "event", label: "b", detail: "" });
    expect(useStreetEventsStore.getState().applied.map((x) => x.label)).toEqual([
      "b", "a",
    ]);
  });

  it("synced mode: future ts goes to pending", () => {
    const st = useStreetEventsStore.getState();
    st.tick(NOW - 5_000, "synced"); // 먼저 synced 모드로 전환
    st.push({ kind: "event", label: "future", detail: "", ts: NOW });
    expect(useStreetEventsStore.getState().pending).toHaveLength(1);
    expect(useStreetEventsStore.getState().applied).toHaveLength(0);
  });

  it("tick moves pending with ts ≤ clock to applied (synced)", () => {
    const st = useStreetEventsStore.getState();
    st.tick(NOW - 10_000, "synced");
    st.push({ kind: "event", label: "p1", detail: "", ts: NOW - 8_000 });
    st.push({ kind: "event", label: "p2", detail: "", ts: NOW - 3_000 });
    st.tick(NOW - 5_000, "synced");
    const s = useStreetEventsStore.getState();
    expect(s.applied.map((x) => x.label)).toContain("p1");
    expect(s.pending.map((x) => x.label)).toEqual(["p2"]);
  });

  it("tick drops pending older than clock - 30s", () => {
    const st = useStreetEventsStore.getState();
    st.tick(NOW - 100_000, "synced");
    st.push({ kind: "event", label: "old", detail: "", ts: NOW - 99_000 });
    st.tick(NOW, "synced"); // old 는 > 30s
    const s = useStreetEventsStore.getState();
    expect(s.applied.find((x) => x.label === "old")).toBeUndefined();
    expect(s.pending.find((x) => x.label === "old")).toBeUndefined();
  });

  it("live tick drains all pending", () => {
    const st = useStreetEventsStore.getState();
    st.tick(NOW - 10_000, "synced");
    st.push({ kind: "event", label: "p1", detail: "", ts: NOW + 1_000 });
    st.push({ kind: "event", label: "p2", detail: "", ts: NOW + 2_000 });
    st.tick(null, "live");
    const s = useStreetEventsStore.getState();
    expect(s.pending).toEqual([]);
    expect(s.applied).toHaveLength(2);
  });

  it("applied caps at 100", () => {
    const st = useStreetEventsStore.getState();
    for (let i = 0; i < 120; i++) {
      st.push({ kind: "event", label: `e${i}`, detail: "" });
    }
    expect(useStreetEventsStore.getState().applied.length).toBe(100);
  });

  it("result debounce still works (1s)", () => {
    const st = useStreetEventsStore.getState();
    st.push({ kind: "result", label: "r", detail: "" });
    st.push({ kind: "result", label: "r", detail: "" }); // within 1s → dropped
    expect(useStreetEventsStore.getState().applied.length).toBe(1);
  });
});
