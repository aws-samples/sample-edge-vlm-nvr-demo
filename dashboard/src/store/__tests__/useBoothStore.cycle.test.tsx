import { describe, it, expect, beforeEach, vi, afterEach } from "vitest";
import {
  useBoothStore,
  BOOTH_IDLE_TIMEOUT_MS,
} from "../useBoothStore";
import type {
  WineDetectEvent,
  WineHeartbeat,
} from "../../types/booth";

const A_DETECT: WineDetectEvent = {
  cycle_id: "1747276800-abcdef012345",
  camera_id: "booth-bar-recorded",
  detected_at: "2026-05-15T07:00:00.000Z",
  wine_count: 2,
  move_details: [
    {
      prev_center: [120, 200],
      curr_center: [155, 210],
      distance_px: 36,
    },
  ],
};

function hb(cycle_id: string, tick: number, moved: boolean): WineHeartbeat {
  return {
    cycle_id,
    tick,
    moved_in_last_1s: moved,
    total_moves_in_window: moved ? tick : 0,
  };
}

describe("useBoothStore — wine cycle lifecycle", () => {
  beforeEach(() => {
    useBoothStore.getState().clear();
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-05-15T07:00:00.000Z"));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("default currentCycle is null", () => {
    expect(useBoothStore.getState().currentCycle).toBeNull();
  });

  it("openCycle sets currentCycle with id, openedAt, ticks=0, lastMoveAt=null", () => {
    useBoothStore.getState().openCycle(A_DETECT);
    const c = useBoothStore.getState().currentCycle;
    expect(c).not.toBeNull();
    expect(c!.id).toBe(A_DETECT.cycle_id);
    expect(c!.openedAt).toBe(Date.parse("2026-05-15T07:00:00.000Z"));
    expect(c!.ticks).toBe(0);
    expect(c!.lastMoveAt).toBeNull();
  });

  it("tickHeartbeat with matching cycle_id increments ticks and updates lastMoveAt only when moved", () => {
    useBoothStore.getState().openCycle(A_DETECT);

    vi.setSystemTime(new Date("2026-05-15T07:00:01.000Z"));
    useBoothStore.getState().tickHeartbeat(hb(A_DETECT.cycle_id, 1, false));
    let c = useBoothStore.getState().currentCycle!;
    expect(c.ticks).toBe(1);
    expect(c.lastMoveAt).toBeNull();

    vi.setSystemTime(new Date("2026-05-15T07:00:02.000Z"));
    useBoothStore.getState().tickHeartbeat(hb(A_DETECT.cycle_id, 2, true));
    c = useBoothStore.getState().currentCycle!;
    expect(c.ticks).toBe(2);
    expect(c.lastMoveAt).toBe(Date.parse("2026-05-15T07:00:02.000Z"));
  });

  it("tickHeartbeat with mismatched cycle_id is ignored", () => {
    useBoothStore.getState().openCycle(A_DETECT);
    useBoothStore
      .getState()
      .tickHeartbeat(hb("other-cycle-id-9999", 1, true));
    const c = useBoothStore.getState().currentCycle!;
    expect(c.id).toBe(A_DETECT.cycle_id);
    expect(c.ticks).toBe(0);
    expect(c.lastMoveAt).toBeNull();
  });

  it("tickHeartbeat with no active cycle is ignored", () => {
    useBoothStore.getState().tickHeartbeat(hb("anything", 1, true));
    expect(useBoothStore.getState().currentCycle).toBeNull();
  });

  it("closeCycle with matching cycle_id resets currentCycle to null", () => {
    useBoothStore.getState().openCycle(A_DETECT);
    useBoothStore.getState().closeCycle(A_DETECT.cycle_id);
    expect(useBoothStore.getState().currentCycle).toBeNull();
  });

  it("closeCycle with mismatched cycle_id leaves currentCycle untouched", () => {
    useBoothStore.getState().openCycle(A_DETECT);
    useBoothStore.getState().closeCycle("stale-cycle-9999");
    expect(useBoothStore.getState().currentCycle).not.toBeNull();
    expect(useBoothStore.getState().currentCycle!.id).toBe(A_DETECT.cycle_id);
  });

  it("openCycle replaces a previous cycle (new cycle_id supersedes)", () => {
    useBoothStore.getState().openCycle(A_DETECT);
    const second: WineDetectEvent = {
      ...A_DETECT,
      cycle_id: "1747276830-fedcba543210",
      detected_at: "2026-05-15T07:00:30.000Z",
    };
    vi.setSystemTime(new Date("2026-05-15T07:00:30.000Z"));
    useBoothStore.getState().openCycle(second);
    const c = useBoothStore.getState().currentCycle!;
    expect(c.id).toBe(second.cycle_id);
    expect(c.openedAt).toBe(Date.parse("2026-05-15T07:00:30.000Z"));
    expect(c.ticks).toBe(0);
  });

  it("BOOTH_IDLE_TIMEOUT_MS is exported and ≥ 30_000", () => {
    expect(BOOTH_IDLE_TIMEOUT_MS).toBeGreaterThanOrEqual(30_000);
  });
});
