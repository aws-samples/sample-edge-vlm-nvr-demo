import { useVideoFps } from "../hooks/useVideoFps";

/**
 * Tiny pill that shows the displayed fps of a <video> element.
 *
 * Renders nothing until rVFC has produced a stable reading. Positioned
 * absolutely so callers just drop it inside a `relative` wrapper next to the
 * video — no layout impact.
 */
export function FpsBadge({ video }: { video: HTMLVideoElement | null }) {
  const fps = useVideoFps(video);
  if (fps == null) return null;
  return (
    <div className="absolute bottom-2 left-2 px-2 py-0.5 rounded bg-black/60 backdrop-blur font-mono text-[10px] uppercase tracking-widest text-panel-accent pointer-events-none">
      {fps} fps
    </div>
  );
}
