import { create } from "zustand";
import type { VehicleClass } from "../types/events";
import { correctCy } from "../components/street/letterbox";
import { applyPending } from "./videoSyncHelpers";

// 30초 window — 붐비는 구역을 "누적 오래 있던 곳" 이 아니라 "지금 붐비는 곳"
// 에 반응시킨다. 이전엔 5분이어서 가장 꾸준히 사람이 지나다니는 보도
// (하단 우측) 에 고정되는 bias 가 있었음.
const WINDOW_MS = 30 * 1000;
const GRID_COLS = 16;
const GRID_ROWS = 9;

// Sparkline: 30s × 10 = 5 분 윈도우
const BUCKET_MS = 30_000;
const BUCKET_COUNT = 10;

type LineCount = { in: number; out: number };
type Detection = {
  epoch_ms: number;
  cx: number;
  cy: number;
  label?: string;
  confidence?: number;
  bbox?: [number, number, number, number];
  frameW?: number;
  frameH?: number;
};

type ResultSnapshot = {
  ts_ms: number;
  person: number;
  vehicleTotal: number;
  vehicleCounts: Record<VehicleClass, number>;
};

type StreetAnalyticsState = {
  // 현재 프레임 기준 오브젝트 수 (edge /result 메시지의 counts.person, vehicle_total).
  // 누적이 아니라 "지금 화면에 몇 명/몇 대" 를 표시한다.
  currentPersonCount: number;
  currentVehicleCount: number;
  // 현재 프레임 차종별 수. /result 의 vehicle_counts 에서 그대로 옴.
  currentVehicleByClass: Record<VehicleClass, number>;
  currentResultAt: number; // epoch_ms of last /result

  personLine: LineCount;
  vehicleLine: LineCount;
  vehicleByClass: Record<VehicleClass, number>;

  detections: Detection[];

  // Sparkline 버킷 — index 0 = 가장 오래됨, index BUCKET_COUNT-1 = 현재.
  personBuckets: number[];
  vehicleBuckets: number[];
  bucketStartedAt: number; // 현재 bucket[last] 가 시작된 epoch_ms

  sessionStartedAt: number;

  // pending/applied 2-layer — VideoClock 동기화용.
  pendingDetections: Array<Detection & { ts_ms: number }>;
  pendingResults: ResultSnapshot[];
  clock: number | null;
  mode: "synced" | "live";
  tick: (clockMs: number | null, mode: "synced" | "live") => void;

  ingestResult: (args: {
    person: number;
    vehicleTotal: number;
    vehicleCounts: Record<VehicleClass, number>;
    epoch_ms: number;
  }) => void;
  ingestLineCrossing: (args: {
    subject: "person" | "vehicle";
    direction: "in" | "out";
    vehicleClass?: VehicleClass;
  }) => void;
  ingestDetection: (d: Detection) => void;
  shiftBucketsIfNeeded: () => void;
  reset: () => void;
};

const zeroVehicleByClass = (): Record<VehicleClass, number> => ({
  bicycle: 0,
  car: 0,
  motorcycle: 0,
  bus: 0,
  truck: 0,
});

const zeroBuckets = (): number[] => Array<number>(BUCKET_COUNT).fill(0);

export const GRID_DIMS = { cols: GRID_COLS, rows: GRID_ROWS } as const;

export function busiestCell(detections: Detection[]): {
  row: number;
  col: number;
  count: number;
  grid: number[][];
} {
  const grid: number[][] = Array.from({ length: GRID_ROWS }, () =>
    Array(GRID_COLS).fill(0),
  );
  let peakR = 0;
  let peakC = 0;
  let peak = 0;
  for (const d of detections) {
    const correctedCy = correctCy(d.cy);
    const r = Math.min(
      GRID_ROWS - 1,
      Math.max(0, Math.floor(correctedCy * GRID_ROWS)),
    );
    const c = Math.min(
      GRID_COLS - 1,
      Math.max(0, Math.floor(d.cx * GRID_COLS)),
    );
    grid[r][c] += 1;
    if (grid[r][c] > peak) {
      peak = grid[r][c];
      peakR = r;
      peakC = c;
    }
  }
  return { row: peakR, col: peakC, count: peak, grid };
}

// shiftBy(n) 번 왼쪽 shift, 오른쪽에 0 push. n 이 BUCKET_COUNT 이상이면 reset.
function shiftArray(arr: number[], n: number): number[] {
  if (n <= 0) return arr;
  if (n >= BUCKET_COUNT) return zeroBuckets();
  return [...arr.slice(n), ...Array<number>(n).fill(0)];
}

export const useStreetAnalyticsStore = create<StreetAnalyticsState>(
  (set, get) => ({
    currentPersonCount: 0,
    currentVehicleCount: 0,
    currentVehicleByClass: zeroVehicleByClass(),
    currentResultAt: 0,
    personLine: { in: 0, out: 0 },
    vehicleLine: { in: 0, out: 0 },
    vehicleByClass: zeroVehicleByClass(),
    detections: [],
    personBuckets: zeroBuckets(),
    vehicleBuckets: zeroBuckets(),
    bucketStartedAt: Date.now(),
    sessionStartedAt: Date.now(),
    pendingDetections: [],
    pendingResults: [],
    clock: null,
    mode: "live",

    ingestResult: ({ person, vehicleTotal, vehicleCounts, epoch_ms }) => {
      const snap: ResultSnapshot = {
        ts_ms: epoch_ms,
        person,
        vehicleTotal,
        vehicleCounts,
      };
      const { mode, clock } = get();
      if (mode === "live" || clock === null || epoch_ms <= clock) {
        set({
          currentPersonCount: person,
          currentVehicleCount: vehicleTotal,
          currentVehicleByClass: vehicleCounts,
          currentResultAt: epoch_ms,
        });
        return;
      }
      set((s) => ({ pendingResults: [...s.pendingResults, snap].slice(-500) }));
    },

    ingestLineCrossing: ({ subject, direction, vehicleClass }) => {
      // 호출 전에 bucket 정렬
      get().shiftBucketsIfNeeded();
      set((s) => {
        const personBuckets = [...s.personBuckets];
        const vehicleBuckets = [...s.vehicleBuckets];
        const last = BUCKET_COUNT - 1;
        if (subject === "person") {
          personBuckets[last] += 1;
          return {
            personLine: {
              ...s.personLine,
              [direction]: s.personLine[direction] + 1,
            },
            personBuckets,
          };
        }
        vehicleBuckets[last] += 1;
        const next = { ...s.vehicleByClass };
        if (vehicleClass && vehicleClass in next) next[vehicleClass] += 1;
        return {
          vehicleLine: {
            ...s.vehicleLine,
            [direction]: s.vehicleLine[direction] + 1,
          },
          vehicleByClass: next,
          vehicleBuckets,
        };
      });
    },

    ingestDetection: (d) => {
      const detection = { ...d, ts_ms: d.epoch_ms };
      const { mode, clock } = get();
      if (mode === "live" || clock === null || d.epoch_ms <= clock) {
        set((s) => {
          const cutoff = d.epoch_ms - WINDOW_MS;
          const pruned = s.detections
            .filter((x) => x.epoch_ms >= cutoff)
            .concat(d)
            .slice(-2000);
          return { detections: pruned };
        });
        return;
      }
      set((s) => ({
        pendingDetections: [...s.pendingDetections, detection].slice(-500),
      }));
    },

    shiftBucketsIfNeeded: () => {
      const now = Date.now();
      const elapsed = now - get().bucketStartedAt;
      if (elapsed < BUCKET_MS) return;
      const steps = Math.floor(elapsed / BUCKET_MS);
      set((s) => ({
        personBuckets: shiftArray(s.personBuckets, steps),
        vehicleBuckets: shiftArray(s.vehicleBuckets, steps),
        bucketStartedAt: s.bucketStartedAt + steps * BUCKET_MS,
      }));
    },

    tick: (clockMs, mode) => {
      const { pendingDetections, pendingResults } = get();
      const det = applyPending(pendingDetections, clockMs, mode);
      const res = applyPending(pendingResults, clockMs, mode);

      if (det.drained.length > 0) {
        set((s) => {
          let merged = s.detections.concat(det.drained);
          if (clockMs !== null && mode === "synced") {
            const cutoff = clockMs - WINDOW_MS;
            merged = merged.filter((x) => x.epoch_ms >= cutoff);
          }
          return { detections: merged.slice(-2000) };
        });
      }

      if (res.drained.length > 0) {
        const latest = res.drained[res.drained.length - 1];
        set({
          currentPersonCount: latest.person,
          currentVehicleCount: latest.vehicleTotal,
          currentVehicleByClass: latest.vehicleCounts,
          currentResultAt: latest.ts_ms,
        });
      }

      set({
        pendingDetections: det.nextPending,
        pendingResults: res.nextPending,
        clock: clockMs,
        mode,
      });
    },

    reset: () =>
      set({
        currentPersonCount: 0,
        currentVehicleCount: 0,
        currentVehicleByClass: zeroVehicleByClass(),
        currentResultAt: 0,
        personLine: { in: 0, out: 0 },
        vehicleLine: { in: 0, out: 0 },
        vehicleByClass: zeroVehicleByClass(),
        detections: [],
        personBuckets: zeroBuckets(),
        vehicleBuckets: zeroBuckets(),
        bucketStartedAt: Date.now(),
        sessionStartedAt: Date.now(),
        pendingDetections: [],
        pendingResults: [],
        clock: null,
        mode: "live",
      }),
  }),
);
