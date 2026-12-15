import { describe, it, expect, beforeEach } from "vitest";
import { useActiveContextStore } from "../useActiveContextStore";

describe("useActiveContextStore", () => {
  beforeEach(() => useActiveContextStore.getState().clear());

  it("starts empty", () => {
    expect(useActiveContextStore.getState().thing).toBeNull();
    expect(useActiveContextStore.getState().role).toBeNull();
  });

  it("set updates thing+role atomically", () => {
    useActiveContextStore.getState().set({ thing: "nvr-live", role: "street" });
    expect(useActiveContextStore.getState().thing).toBe("nvr-live");
    expect(useActiveContextStore.getState().role).toBe("street");
  });

  it("clear resets to null", () => {
    useActiveContextStore.getState().set({ thing: "nvr-live", role: "booth" });
    useActiveContextStore.getState().clear();
    expect(useActiveContextStore.getState().thing).toBeNull();
  });
});
