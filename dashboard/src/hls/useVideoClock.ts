import { useEffect } from "react";
import Hls, { Events } from "hls.js";
import { useVideoClockStore } from "../store/useVideoClockStore";

const IDLE_FALLBACK_MS = 30_000;
const THROTTLE_MS = 100;

let pdtWarned = false;

export function useVideoClock(
  hls: Hls | null,
  video: HTMLVideoElement | null,
  enabled: boolean,
) {
  useEffect(() => {
    if (!enabled) return;
    if (!hls || !video) {
      useVideoClockStore.getState().setLive();
      return;
    }

    let lastFrag: { pdt: number; start: number } | null = null;
    let lastFragAt = 0;
    let lastSetAt = 0;
    let rafId: number | null = null;

    const onFragLoaded = (
      _evt: Events.FRAG_LOADED,
      data: { frag?: { programDateTime?: number | null; start?: number } },
    ) => {
      const f = data.frag;
      if (
        !f ||
        f.programDateTime == null ||
        !Number.isFinite(f.programDateTime) ||
        typeof f.start !== "number"
      ) {
        if (!pdtWarned) {
          console.warn(
            "[useVideoClock] FRAG_LOADED without programDateTime — falling back to live mode",
          );
          pdtWarned = true;
        }
        useVideoClockStore.getState().setLive();
        return;
      }
      lastFrag = { pdt: f.programDateTime as number, start: f.start };
      lastFragAt = Date.now();
    };

    hls.on(Hls.Events.FRAG_LOADED, onFragLoaded);

    const tick = () => {
      rafId = requestAnimationFrame(tick);
      const now = Date.now();
      if (now - lastSetAt < THROTTLE_MS) return;
      // 폴백 조건
      if (!lastFrag || now - lastFragAt > IDLE_FALLBACK_MS) {
        useVideoClockStore.getState().setLive();
        lastSetAt = now;
        return;
      }
      if (video.paused || video.readyState < 2) {
        useVideoClockStore.getState().setLive();
        lastSetAt = now;
        return;
      }
      useVideoClockStore
        .getState()
        .setFromFrag(lastFrag.pdt, lastFrag.start, video.currentTime);
      lastSetAt = now;
    };
    rafId = requestAnimationFrame(tick);

    return () => {
      if (rafId !== null) cancelAnimationFrame(rafId);
      hls.off(Hls.Events.FRAG_LOADED, onFragLoaded);
      useVideoClockStore.getState().setLive();
    };
  }, [hls, video, enabled]);
}
