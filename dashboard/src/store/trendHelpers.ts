export type PedestrianTrend = "up" | "flat" | "down";

const RECENT_WINDOW_MS = 60_000;
const PAST_WINDOW_MS = 300_000;
const TREND_THRESHOLD_PCT = 0.15;

type DetectionLike = { epoch_ms: number; label?: string };

/**
 * Compare the last 60s person rate against the 60-300s past window.
 * Returns null when either window has no data (cannot compute).
 * Only the ≥15% relative gap flips up/down; otherwise flat.
 */
export function calcPedestrianTrend(
  detections: readonly DetectionLike[],
  now: number,
): PedestrianTrend | null {
  const recentStart = now - RECENT_WINDOW_MS;
  const pastStart = now - PAST_WINDOW_MS;

  let recentCount = 0;
  let pastCount = 0;
  for (const d of detections) {
    if (d.label !== "person") continue;
    if (d.epoch_ms >= recentStart && d.epoch_ms <= now) {
      recentCount += 1;
    } else if (d.epoch_ms >= pastStart && d.epoch_ms < recentStart) {
      pastCount += 1;
    }
  }

  // Past window has zero → cannot compare.
  if (pastCount === 0) return null;

  const recentRate = recentCount / (RECENT_WINDOW_MS / 1000);
  const pastRate = pastCount / ((PAST_WINDOW_MS - RECENT_WINDOW_MS) / 1000);

  const relDiff = (recentRate - pastRate) / pastRate;
  if (relDiff >= TREND_THRESHOLD_PCT) return "up";
  if (relDiff <= -TREND_THRESHOLD_PCT) return "down";
  return "flat";
}
