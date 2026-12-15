export type Timestamped = { ts_ms: number };

export const PENDING_DROP_MS = 30_000;
const SKEW_LIMIT_MS = 60_000;

// ts_ms 가 적절하지 않으면 now 로 fallback.
// 우선순위: capturedAt (ISO8601) → ts → now.
export function resolveTs(
  capturedAt: string | undefined,
  ts: number | undefined,
  nowMs: number,
): number {
  if (capturedAt) {
    const parsed = Date.parse(capturedAt);
    if (Number.isFinite(parsed) && Math.abs(parsed - nowMs) <= SKEW_LIMIT_MS) {
      return parsed;
    }
  }
  if (typeof ts === "number" && Math.abs(ts - nowMs) <= SKEW_LIMIT_MS) {
    return ts;
  }
  return nowMs;
}

export type ApplyResult<T extends Timestamped> = {
  nextPending: T[];
  drained: T[]; // ts_ms 오름차순
  dropped: T[]; // ts_ms 오름차순, 30s 이상 old
};

export function applyPending<T extends Timestamped>(
  pending: T[],
  clockMs: number | null,
  mode: "synced" | "live",
): ApplyResult<T> {
  if (mode === "live" || clockMs === null) {
    const sorted = [...pending].sort((a, b) => a.ts_ms - b.ts_ms);
    return { nextPending: [], drained: sorted, dropped: [] };
  }
  const dropCutoff = clockMs - PENDING_DROP_MS;
  const drained: T[] = [];
  const dropped: T[] = [];
  const nextPending: T[] = [];
  for (const item of pending) {
    if (item.ts_ms < dropCutoff) dropped.push(item);
    else if (item.ts_ms <= clockMs) drained.push(item);
    else nextPending.push(item);
  }
  drained.sort((a, b) => a.ts_ms - b.ts_ms);
  dropped.sort((a, b) => a.ts_ms - b.ts_ms);
  return { nextPending, drained, dropped };
}
