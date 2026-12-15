import { create } from "zustand";
import { VEHICLE_CLASSES, type VehicleClass } from "../types/events";

export type VlmModelId =
  | "yolo11x"
  | "smolvlm2-256m"
  | "smolvlm2-500m"
  | "smolvlm2-2b";

export const VLM_MODEL_IDS: readonly VlmModelId[] = [
  "yolo11x",
  "smolvlm2-256m",
  "smolvlm2-500m",
  "smolvlm2-2b",
];

export type VlmResultFrame = {
  capturedAt: number; // epoch ms
  inferenceMs: number;
  persons: number;
  vehicles: number;
  vehicleBreakdown: Record<VehicleClass, number>;
  error?: string;
};

export type VlmStat = {
  latencyMsP50: number;
  latencyMsP95: number;
  fpsLast30s: number;
  vramUsedMb: number;
  vramTotalMb: number;
  uptimeS: number;
};

type Slot = {
  latest?: VlmResultFrame;
  stat?: VlmStat;
  lastSeenAt: number; // epoch ms of most recent /result
};

type State = {
  byModel: Record<VlmModelId, Slot>;
  ingestResult: (modelId: VlmModelId, frame: VlmResultFrame) => void;
  ingestStat: (modelId: VlmModelId, stat: VlmStat) => void;
  reset: () => void;
};

const emptyBreakdown = (): Record<VehicleClass, number> => ({
  bicycle: 0,
  car: 0,
  motorcycle: 0,
  bus: 0,
  truck: 0,
});

const emptySlot = (): Slot => ({ lastSeenAt: 0 });

const emptyByModel = (): Record<VlmModelId, Slot> => ({
  "yolo11x": emptySlot(),
  "smolvlm2-256m": emptySlot(),
  "smolvlm2-500m": emptySlot(),
  "smolvlm2-2b": emptySlot(),
});

export const useVlmCompareStore = create<State>((set) => ({
  byModel: emptyByModel(),
  ingestResult: (modelId, frame) =>
    set((s) => ({
      byModel: {
        ...s.byModel,
        [modelId]: {
          latest: frame,
          stat: s.byModel[modelId].stat,
          lastSeenAt: Date.now(),
        },
      },
    })),
  ingestStat: (modelId, stat) =>
    set((s) => ({
      byModel: {
        ...s.byModel,
        [modelId]: { ...s.byModel[modelId], stat },
      },
    })),
  reset: () => set({ byModel: emptyByModel() }),
}));

// ── Adapters (MqttProvider uses these to route payloads into the store) ─

// VLM EC2 publishes this shape on demo/test/street/vlm/{model_id}/result:
//   {model_id, captured_at, inference_ms, persons, vehicles,
//    vehicle_breakdown:{car,bus,truck,bicycle,motorcycle}, [error, raw]}
export function adaptVlmResultPayload(payload: unknown): VlmResultFrame | null {
  if (!payload || typeof payload !== "object") return null;
  const p = payload as Record<string, unknown>;
  const capturedStr = typeof p.captured_at === "string" ? p.captured_at : "";
  const capturedAt = Date.parse(capturedStr) || Date.now();
  const inferenceMs = typeof p.inference_ms === "number" ? p.inference_ms : 0;
  if (typeof p.error === "string") {
    return {
      capturedAt,
      inferenceMs,
      persons: 0,
      vehicles: 0,
      vehicleBreakdown: emptyBreakdown(),
      error: p.error,
    };
  }
  const breakdownIn = (p.vehicle_breakdown as Record<string, unknown>) ?? {};
  const vehicleBreakdown = emptyBreakdown();
  for (const k of VEHICLE_CLASSES) {
    const v = breakdownIn[k];
    vehicleBreakdown[k] = typeof v === "number" ? Math.max(0, v | 0) : 0;
  }
  return {
    capturedAt,
    inferenceMs,
    persons: typeof p.persons === "number" ? Math.max(0, p.persons | 0) : 0,
    vehicles: typeof p.vehicles === "number" ? Math.max(0, p.vehicles | 0) : 0,
    vehicleBreakdown,
  };
}

export function adaptVlmStatPayload(payload: unknown): VlmStat | null {
  if (!payload || typeof payload !== "object") return null;
  const p = payload as Record<string, unknown>;
  const num = (key: string): number =>
    typeof p[key] === "number" ? (p[key] as number) : 0;
  return {
    latencyMsP50: num("latency_ms_p50"),
    latencyMsP95: num("latency_ms_p95"),
    fpsLast30s: num("fps_last_30s"),
    vramUsedMb: num("vram_used_mb"),
    vramTotalMb: num("vram_total_mb"),
    uptimeS: num("uptime_s"),
  };
}

// Legacy YOLO /result (demo/nvr/demo-street-recorded/result) → same shape so
// the VLM Lab card can render YOLO in slot[0].
export function adaptYoloResultPayload(payload: unknown): VlmResultFrame | null {
  if (!payload || typeof payload !== "object") return null;
  const p = payload as Record<string, unknown>;
  const capturedStr = typeof p.captured_at === "string" ? p.captured_at : "";
  const capturedAt = Date.parse(capturedStr) || Date.now();
  const counts = (p.counts as Record<string, number>) ?? {};
  const persons = typeof counts["person"] === "number" ? counts["person"] : 0;
  const vehicleCountsIn =
    (p.vehicle_counts as Record<string, number>) ?? {};
  const vehicleBreakdown = emptyBreakdown();
  for (const k of VEHICLE_CLASSES) {
    const v = vehicleCountsIn[k];
    vehicleBreakdown[k] = typeof v === "number" ? Math.max(0, v | 0) : 0;
  }
  const vehicles =
    typeof p.vehicle_total === "number"
      ? Math.max(0, p.vehicle_total | 0)
      : Object.values(vehicleBreakdown).reduce((a, b) => a + b, 0);
  const inferenceMs =
    typeof p.inference_ms === "number" ? Math.max(0, p.inference_ms | 0) : 0;
  return {
    capturedAt,
    inferenceMs,
    persons: Math.max(0, persons | 0),
    vehicles,
    vehicleBreakdown,
  };
}
