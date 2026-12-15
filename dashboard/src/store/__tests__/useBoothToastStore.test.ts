import { beforeEach, describe, expect, it, vi } from "vitest";
import { toast } from "sonner";
import { useBoothToastStore } from "../useBoothToastStore";
import type {
  AgentTimelineEvent,
  GuideCardPayload,
  WineDetectEvent,
  WineHeartbeat,
  WineCycleEnd,
  WineDetectionFrame,
} from "../../types/booth";

vi.mock("sonner", () => ({
  toast: {
    info: vi.fn(),
    loading: vi.fn(),
    success: vi.fn(),
    warning: vi.fn(),
    dismiss: vi.fn(),
  },
}));

vi.mock("../../api/cameras", () => ({
  getHlsClipSession: vi.fn(async () => ({
    stream_name: "demo-booth-bar-live",
    mode: "ON_DEMAND" as const,
    url: "https://example/clip.m3u8",
    expires_in_seconds: 300,
    issued_at: 0,
  })),
}));

const ev = (cycle_id: string): WineDetectEvent => ({
  cycle_id,
  camera_id: "demo-booth-bar-live",
  detected_at: new Date().toISOString(),
  wine_count: 1,
  move_details: [],
});
const hb = (cycle_id: string, tick = 1): WineHeartbeat => ({
  cycle_id, tick, moved_in_last_1s: true, total_moves_in_window: 1,
});
const ce = (cycle_id: string): WineCycleEnd => ({ cycle_id });
const guide = (cycle_id: string): GuideCardPayload => ({
  display_id: cycle_id,
  captured_at: new Date().toISOString(),
  situation: "와인 1병", behavior: "이동", estimate: "관심",
  action: "응대 권장", urgency: "medium", confidence: 0.8, fallback: false,
});

beforeEach(() => {
  vi.clearAllMocks();
  useBoothToastStore.setState({
    cycles: {},
    activeCycleId: null,
    modalCycleId: null,
    detectionRing: [],
  });
});

describe("useBoothToastStore — state machine", () => {
  it("applyEvent creates a DETECTED cycle and sets activeCycleId", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c1"));
    const s = useBoothToastStore.getState();
    expect(s.activeCycleId).toBe("c1");
    expect(s.cycles["c1"].state).toBe("detected");
    expect(s.cycles["c1"].env).toBe("live");
  });

  it("applyHeartbeat advances DETECTED → OBSERVING and stores last_heartbeat", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c1"));
    useBoothToastStore.getState().applyHeartbeat("live", hb("c1", 3));
    const c = useBoothToastStore.getState().cycles["c1"];
    expect(c.state).toBe("observing");
    expect(c.last_heartbeat?.tick).toBe(3);
  });

  it("applyHeartbeat with unknown cycle_id is ignored", () => {
    useBoothToastStore.getState().applyHeartbeat("live", hb("ghost"));
    expect(useBoothToastStore.getState().cycles["ghost"]).toBeUndefined();
  });

  it("applyCycleEnd advances OBSERVING → UPLOADING and stores cycleEndAt", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c1"));
    useBoothToastStore.getState().applyHeartbeat("live", hb("c1"));
    useBoothToastStore.getState().applyCycleEnd("live", ce("c1"));
    const c = useBoothToastStore.getState().cycles["c1"];
    expect(c.state).toBe("uploading");
    expect(c.cycleEndAt).not.toBeNull();
  });

  it("agent_timeline.fetch_clip transitions UPLOADING → FETCHING", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c1"));
    useBoothToastStore.getState().applyCycleEnd("live", ce("c1"));
    const step: AgentTimelineEvent = {
      tool: "fetch_clip", at_ms: 100,
      result: { source: "edge_payload", size_bytes: 250_000 },
    };
    useBoothToastStore.getState().applyAgentTimelineStep("live", "c1", step);
    expect(useBoothToastStore.getState().cycles["c1"].state).toBe("fetching");
  });

  it("agent_timeline.analyze transitions FETCHING → ANALYZING", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c1"));
    useBoothToastStore.getState().applyCycleEnd("live", ce("c1"));
    useBoothToastStore.getState().applyAgentTimelineStep("live", "c1", {
      tool: "fetch_clip", at_ms: 100, result: { size_bytes: 100 },
    });
    useBoothToastStore.getState().applyAgentTimelineStep("live", "c1", {
      tool: "analyze", at_ms: 200, result: { urgency: "low", confidence: 0.7 },
    });
    expect(useBoothToastStore.getState().cycles["c1"].state).toBe("analyzing");
  });

  it("detect.duplicate marks cycle SKIPPED", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c1"));
    useBoothToastStore.getState().applyAgentTimelineStep("live", "c1", {
      tool: "detect", at_ms: 0, result: { status: "duplicate", cycle_id: "c1" },
    });
    expect(useBoothToastStore.getState().cycles["c1"].state).toBe("skipped");
  });

  it("analyze.error sets fallback flag without advancing past analyzing", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c1"));
    useBoothToastStore.getState().applyCycleEnd("live", ce("c1"));
    useBoothToastStore.getState().applyAgentTimelineStep("live", "c1", {
      tool: "analyze", at_ms: 200,
      result: { error: "ClientError", fallback: true },
    });
    const c = useBoothToastStore.getState().cycles["c1"];
    expect(c.state).toBe("analyzing");
    expect(c.fallback).toBe(true);
  });

  it("applyGuideCard with no prior cycle creates a virtual READY cycle", () => {
    useBoothToastStore.getState().applyGuideCard("live", guide("c-virtual"));
    const c = useBoothToastStore.getState().cycles["c-virtual"];
    expect(c).toBeDefined();
    expect(c.state).toBe("ready");
    expect(c.guide_card?.display_id).toBe("c-virtual");
  });

  it("applyGuideCard advances ANALYZING → READY", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c1"));
    useBoothToastStore.getState().applyCycleEnd("live", ce("c1"));
    useBoothToastStore.getState().applyGuideCard("live", guide("c1"));
    expect(useBoothToastStore.getState().cycles["c1"].state).toBe("ready");
  });

  it("guide_card with fallback=true sets entry.fallback", () => {
    useBoothToastStore.getState().applyGuideCard("live", {
      ...guide("c-fb"), fallback: true,
    });
    const c = useBoothToastStore.getState().cycles["c-fb"];
    expect(c.fallback).toBe(true);
  });

  it("late heartbeat after cloud advance does not regress state", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c1"));
    useBoothToastStore.getState().applyCycleEnd("live", ce("c1"));
    useBoothToastStore.getState().applyAgentTimelineStep("live", "c1", {
      tool: "fetch_clip", at_ms: 100, result: { size_bytes: 100 },
    });
    // straggler heartbeat after Lambda already advanced past uploading
    useBoothToastStore.getState().applyHeartbeat("live", hb("c1", 4));
    const c = useBoothToastStore.getState().cycles["c1"];
    expect(c.state).toBe("fetching");
    expect(c.last_heartbeat?.tick).toBe(4);
  });

  it("openModal flips modalCycleId and marks cycle DISMISSED on closeModal", () => {
    useBoothToastStore.getState().applyGuideCard("live", guide("c1"));
    useBoothToastStore.getState().openModal("c1");
    expect(useBoothToastStore.getState().modalCycleId).toBe("c1");
    useBoothToastStore.getState().closeModal();
    expect(useBoothToastStore.getState().modalCycleId).toBeNull();
    expect(useBoothToastStore.getState().cycles["c1"].state).toBe("dismissed");
  });

  it("applyAgentTimelineStep appends to entry timeline", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c1"));
    const step: AgentTimelineEvent = { tool: "detect", at_ms: 0, result: { cycle_id: "c1" } };
    useBoothToastStore.getState().applyAgentTimelineStep("live", "c1", step);
    expect(useBoothToastStore.getState().cycles["c1"].agent_timeline).toEqual([step]);
  });

  it("new cycle supersedes in-flight cycles to keep one active toast", () => {
    // c1 in analyzing state when c2 arrives → c1 must flip to skipped
    useBoothToastStore.getState().applyEvent("live", ev("c1"));
    useBoothToastStore.getState().applyCycleEnd("live", ce("c1"));
    useBoothToastStore.getState().applyAgentTimelineStep("live", "c1", {
      tool: "fetch_clip", at_ms: 100, result: { size_bytes: 100 },
    });
    useBoothToastStore.getState().applyAgentTimelineStep("live", "c1", {
      tool: "analyze", at_ms: 200, result: { urgency: "low", confidence: 0.6 },
    });
    expect(useBoothToastStore.getState().cycles["c1"].state).toBe("analyzing");

    useBoothToastStore.getState().applyEvent("live", ev("c2"));
    const s = useBoothToastStore.getState();
    expect(s.cycles["c1"].state).toBe("skipped");
    expect(s.cycles["c2"].state).toBe("detected");
    expect(s.activeCycleId).toBe("c2");
  });

  it("new cycle does NOT supersede a ready cycle (user can still open modal)", () => {
    useBoothToastStore.getState().applyGuideCard("live", guide("c1"));
    expect(useBoothToastStore.getState().cycles["c1"].state).toBe("ready");
    useBoothToastStore.getState().applyEvent("live", ev("c2"));
    const s = useBoothToastStore.getState();
    expect(s.cycles["c1"].state).toBe("ready");
    expect(s.cycles["c2"].state).toBe("detected");
  });

  it("gcCycles drops cycles older than 5 minutes", () => {
    useBoothToastStore.getState().applyGuideCard("live", guide("old"));
    useBoothToastStore.setState((s) => ({
      cycles: { ...s.cycles, old: { ...s.cycles["old"], openedAt: Date.now() - 6 * 60_000 } },
    }));
    useBoothToastStore.getState().gcCycles();
    expect(useBoothToastStore.getState().cycles["old"]).toBeUndefined();
  });

  it("gcCycles caps cycles at 32 oldest dropped first", () => {
    for (let i = 0; i < 40; i++) {
      useBoothToastStore.getState().applyEvent("live", ev(`c${i}`));
    }
    useBoothToastStore.getState().gcCycles();
    const ids = Object.keys(useBoothToastStore.getState().cycles);
    expect(ids.length).toBe(32);
    expect(ids).toContain("c39");
    expect(ids).not.toContain("c0");
  });

  it("pushDetection holds frames in 30s ring when no active cycle", () => {
    const frame: WineDetectionFrame = {
      camera_id: "x", captured_at: new Date().toISOString(),
      frame_width: 100, frame_height: 100, detections: [],
    };
    useBoothToastStore.getState().pushDetection("live", frame);
    expect(useBoothToastStore.getState().detectionRing.length).toBe(1);
  });
});

describe("useBoothToastStore — sonner emission", () => {
  beforeEach(() => {
    (toast.info as ReturnType<typeof vi.fn>).mockClear();
    (toast.loading as ReturnType<typeof vi.fn>).mockClear();
    (toast.success as ReturnType<typeof vi.fn>).mockClear();
    (toast.warning as ReturnType<typeof vi.fn>).mockClear();
    (toast.dismiss as ReturnType<typeof vi.fn>).mockClear();
  });

  it("emits toast.info on DETECTED with edge-only copy (no Pegasus mention)", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c-info"));
    const m = (toast.info as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(m[0]).toContain("관찰");
    expect(m[0]).not.toContain("Pegasus");
    expect(m[0]).not.toContain("Bedrock");
    expect(m[1]).toMatchObject({ id: "booth-cycle-c-info" });
  });

  it("emits toast.loading on OBSERVING with edge-tracking copy + tick counter", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c-pen"));
    useBoothToastStore.getState().applyHeartbeat("live", hb("c-pen", 2));
    const calls = (toast.loading as ReturnType<typeof vi.fn>).mock.calls;
    const last = calls[calls.length - 1];
    expect(last[0]).toContain("엣지");
    expect(last[0]).not.toContain("Pegasus");
    expect(last[1].description).toContain("2s");
    // 1.2.x: loading 토스트는 finite duration 으로 둬서 lambda 가 silently
    // 죽어도 영원히 살아남지 않게 한다. 정상 흐름은 다음 step 토스트가 같은
    // id 로 덮어써서 timer 가 reset 됨.
    expect(last[1]).toMatchObject({ id: "booth-cycle-c-pen" });
    expect(last[1].duration).toBeGreaterThan(0);
    expect(Number.isFinite(last[1].duration)).toBe(true);
  });

  it("emits toast.loading on UPLOADING with clip-upload copy", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c-up"));
    useBoothToastStore.getState().applyCycleEnd("live", ce("c-up"));
    const calls = (toast.loading as ReturnType<typeof vi.fn>).mock.calls;
    const last = calls[calls.length - 1];
    expect(last[0]).toContain("업로드");
  });

  it("emits toast.loading on ANALYZING with Pegasus copy (NOT Bedrock)", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c-an"));
    useBoothToastStore.getState().applyCycleEnd("live", ce("c-an"));
    useBoothToastStore.getState().applyAgentTimelineStep("live", "c-an", {
      tool: "fetch_clip", at_ms: 100, result: { size_bytes: 100 },
    });
    useBoothToastStore.getState().applyAgentTimelineStep("live", "c-an", {
      tool: "analyze", at_ms: 200, result: { urgency: "low", confidence: 0.5 },
    });
    const calls = (toast.loading as ReturnType<typeof vi.fn>).mock.calls;
    const last = calls[calls.length - 1];
    expect(last[0]).toContain("Pegasus");
    expect(last[0]).not.toContain("Bedrock");
  });

  it("emits toast.success on READY with 10s duration and action", () => {
    useBoothToastStore.getState().applyGuideCard("live", guide("c-rdy"));
    const m = (toast.success as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(m[1]).toMatchObject({ id: "booth-cycle-c-rdy", duration: 10000 });
    expect(typeof m[1].action.onClick).toBe("function");
  });

  it("emits toast.warning on READY when fallback=true", () => {
    useBoothToastStore.getState().applyGuideCard("live", {
      ...guide("c-fb"), fallback: true,
    });
    const m = (toast.warning as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(m[0]).toContain("신뢰도");
    expect(m[1]).toMatchObject({ id: "booth-cycle-c-fb" });
  });

  it("emits toast.warning on detect.duplicate (skipped)", () => {
    useBoothToastStore.getState().applyEvent("live", ev("c-dup"));
    useBoothToastStore.getState().applyAgentTimelineStep("live", "c-dup", {
      tool: "detect", at_ms: 0, result: { status: "duplicate", cycle_id: "c-dup" },
    });
    const m = (toast.warning as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(m[1].description).toContain("duplicate");
  });

  it("openModal dismisses the toast", () => {
    useBoothToastStore.getState().applyGuideCard("live", guide("c-mod"));
    useBoothToastStore.getState().openModal("c-mod");
    expect(toast.dismiss).toHaveBeenCalledWith("booth-cycle-c-mod");
  });
});
