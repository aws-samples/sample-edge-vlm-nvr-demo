import { useEffect, useState } from "react";

/**
 * Measure the *displayed* fps of an <video> element.
 *
 * Uses requestVideoFrameCallback (Chromium / Safari 16+ / Firefox 132+) which
 * fires once per painted frame — works for both HLS (MSE) and WebRTC tracks.
 * Returns null until enough frames have been observed for a stable read.
 *
 * Falls back to null on browsers without rVFC instead of guessing — a wrong
 * number on a demo screen is worse than no number.
 */
export function useVideoFps(video: HTMLVideoElement | null): number | null {
  const [fps, setFps] = useState<number | null>(null);

  useEffect(() => {
    if (!video) return;
    type VideoEl = HTMLVideoElement & {
      requestVideoFrameCallback?: (
        cb: (now: number, meta: unknown) => void,
      ) => number;
      cancelVideoFrameCallback?: (id: number) => void;
    };
    const v = video as VideoEl;
    if (typeof v.requestVideoFrameCallback !== "function") return;

    let cancelled = false;
    let handle: number | null = null;
    let windowStart = performance.now();
    let count = 0;

    const tick = (now: number) => {
      if (cancelled) return;
      count += 1;
      const elapsed = now - windowStart;
      if (elapsed >= 1000) {
        // Ignore tiny windows (paused, tab hidden) where elapsed barely moves.
        const measured = (count * 1000) / elapsed;
        setFps(Math.round(measured));
        windowStart = now;
        count = 0;
      }
      handle = v.requestVideoFrameCallback!(tick);
    };

    handle = v.requestVideoFrameCallback(tick);

    return () => {
      cancelled = true;
      if (handle != null && typeof v.cancelVideoFrameCallback === "function") {
        v.cancelVideoFrameCallback(handle);
      }
    };
  }, [video]);

  return fps;
}
