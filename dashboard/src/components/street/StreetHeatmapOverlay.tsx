import { useEffect, useRef } from "react";
import {
  busiestCell,
  GRID_DIMS,
  useStreetAnalyticsStore,
} from "../../store/useStreetAnalyticsStore";

// Compute the inner rectangle that an `object-contain` <video> actually
// paints into, given the container size. The <video> sits in the same
// stacking context as this overlay, so we mirror its letterbox margins
// here — without it, the heatmap grid is stretched to the container and
// drifts off whenever the container's aspect ratio differs from the
// track's native aspect.
function letterboxRect(
  containerW: number,
  containerH: number,
  videoW: number,
  videoH: number,
): { x: number; y: number; w: number; h: number } {
  if (
    !Number.isFinite(videoW) ||
    !Number.isFinite(videoH) ||
    videoW <= 0 ||
    videoH <= 0
  ) {
    return { x: 0, y: 0, w: containerW, h: containerH };
  }
  const containerRatio = containerW / containerH;
  const videoRatio = videoW / videoH;
  if (videoRatio > containerRatio) {
    // Wider track → vertical letterbox (top/bottom black bars).
    const h = containerW / videoRatio;
    return { x: 0, y: (containerH - h) / 2, w: containerW, h };
  }
  // Taller track → horizontal letterbox (left/right black bars).
  const w = containerH * videoRatio;
  return { x: (containerW - w) / 2, y: 0, w, h: containerH };
}

export function StreetHeatmapOverlay() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const wrapperRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const wrapper = wrapperRef.current;
    if (!canvas || !wrapper) return;

    const findVideo = () =>
      document.querySelector<HTMLVideoElement>(
        '[data-testid="street-webrtc-video"]',
      );

    const resize = () => {
      const rect = wrapper.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.max(1, Math.floor(rect.width * dpr));
      canvas.height = Math.max(1, Math.floor(rect.height * dpr));
      canvas.style.width = `${rect.width}px`;
      canvas.style.height = `${rect.height}px`;
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(wrapper);

    let rafId = 0;
    let timerId: ReturnType<typeof setTimeout> | null = null;

    const draw = () => {
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      const detections = useStreetAnalyticsStore.getState().detections;
      const { row: peakR, col: peakC, count, grid } = busiestCell(detections);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      if (count === 0) return;

      // Heatmap grid lives inside the visible-video rectangle, not the
      // whole canvas. We need video dimensions in *canvas* pixels (which
      // are container pixels × dpr).
      const video = findVideo();
      const videoW = video?.videoWidth ?? 0;
      const videoH = video?.videoHeight ?? 0;
      const inner = letterboxRect(canvas.width, canvas.height, videoW, videoH);

      const cellW = inner.w / GRID_DIMS.cols;
      const cellH = inner.h / GRID_DIMS.rows;

      for (let r = 0; r < GRID_DIMS.rows; r++) {
        for (let c = 0; c < GRID_DIMS.cols; c++) {
          const v = grid[r][c];
          if (v === 0) continue;
          const intensity = v / count;
          const isPeak = r === peakR && c === peakC;
          ctx.fillStyle = isPeak
            ? "rgba(255, 107, 107, 0.55)"
            : `rgba(125, 249, 255, ${(0.15 + 0.5 * intensity).toFixed(3)})`;
          ctx.fillRect(
            inner.x + c * cellW,
            inner.y + r * cellH,
            cellW,
            cellH,
          );
          if (isPeak) {
            ctx.strokeStyle = "rgba(255, 107, 107, 1)";
            ctx.lineWidth = Math.max(1, Math.floor(cellW / 40));
            ctx.strokeRect(
              inner.x + c * cellW + 0.5,
              inner.y + r * cellH + 0.5,
              cellW - 1,
              cellH - 1,
            );
          }
        }
      }
    };

    const tick = () => {
      draw();
      timerId = setTimeout(() => {
        rafId = requestAnimationFrame(tick);
      }, 1000);
    };
    tick();

    return () => {
      ro.disconnect();
      if (timerId) clearTimeout(timerId);
      if (rafId) cancelAnimationFrame(rafId);
    };
  }, []);

  return (
    <div
      ref={wrapperRef}
      className="absolute inset-0 pointer-events-none"
    >
      <canvas ref={canvasRef} className="w-full h-full" />
    </div>
  );
}
