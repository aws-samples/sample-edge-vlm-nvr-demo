import { useEffect, useRef } from "react";
import { useBoothToastStore } from "../../store/useBoothToastStore";
import { GuideCard } from "./GuideCard";
import { AgentTimeline } from "./AgentTimeline";
import { HlsPlayer } from "../HlsPlayer";
import { WineDetailPanel } from "./WineDetailPanel";

export function BoothEventModal() {
  const cycle = useBoothToastStore((s) =>
    s.modalCycleId ? s.cycles[s.modalCycleId] ?? null : null,
  );
  const closeModal = useBoothToastStore((s) => s.closeModal);
  const retryClip = useBoothToastStore((s) => s.retryClip);
  const cardRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!cycle) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeModal();
    };
    window.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    cardRef.current?.focus();
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [cycle, closeModal]);

  if (!cycle) return null;
  const env = cycle.env;
  const envClass = env === "live"
    ? "bg-emerald-500/20 border-emerald-500/60 text-emerald-300"
    : "bg-amber-500/20 border-amber-500/60 text-amber-300";
  // Spec §5.3: when guide_card has no clip window, hide the clip area AND
  // shrink the modal so it doesn't render a wide empty pane.
  const hasClipPane = !!cycle.guide_card?.clip_start;
  const wineMeta = cycle.guide_card?.picked_wine_meta ?? null;
  // 4-pane wide layout when clip + wine meta exist — video / wine / analysis / timeline,
  // each in its own full-height column so nothing scrolls or shrinks.
  // 2-pane when clip-only. Compact narrow modal otherwise.
  const layout: "quad" | "duo" | "compact" = hasClipPane
    ? wineMeta
      ? "quad"
      : "duo"
    : "compact";
  const widthClass =
    layout === "quad"
      ? "w-[min(1720px,98vw)]"
      : layout === "duo"
      ? "w-[min(1100px,94vw)]"
      : "w-[min(640px,92vw)]";

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="booth-modal-title"
      className="fixed inset-0 z-50 flex items-center justify-center"
    >
      <div
        data-testid="modal-backdrop"
        className="absolute inset-0 bg-black/70 backdrop-blur-sm"
        onClick={closeModal}
      />
      <div
        ref={cardRef}
        tabIndex={-1}
        className={`relative ${widthClass} max-h-[92vh] flex flex-col rounded-lg border border-slate-700 bg-panel-bg shadow-2xl`}
      >
        <header className="flex items-center gap-3 px-4 py-3 border-b border-slate-800 shrink-0">
          <span
            id="booth-modal-title"
            className="font-display text-sm font-black text-white"
          >
            🍷 Booth 이벤트 분석
          </span>
          <span className={`px-2 py-0.5 rounded font-display text-[10px] font-black uppercase tracking-widest border ${envClass}`}>
            {env === "live" ? "LIVE" : "REC"}
          </span>
          <span className="font-mono text-[10px] text-slate-500 uppercase tracking-widest">
            cycle {cycle.cycle_id.slice(-6)}
          </span>
          <button
            aria-label="닫기"
            onClick={closeModal}
            className="ml-auto px-2 py-1 rounded text-slate-400 hover:text-white hover:bg-slate-800"
          >
            ✕
          </button>
        </header>

        {layout === "quad" ? (
          <div className="grid md:grid-cols-[6fr_5fr_5fr_4fr] grid-cols-1 gap-3 p-4 flex-1 min-h-0">
            {/* COL 1 — video, fills its column */}
            <div className="min-w-0 min-h-0 flex flex-col">
              <ModalClipPlayer
                cycleId={cycle.cycle_id}
                retryClip={retryClip}
                fill
              />
            </div>
            {/* COL 2 — customer-facing wine detail (full height, scroll if tall) */}
            <div className="min-w-0 min-h-0 overflow-y-auto">
              {wineMeta ? (
                <WineDetailPanel meta={wineMeta} variant="customer" />
              ) : null}
            </div>
            {/* COL 3 — AI 소믈리에 분석 카드 (full height).
                Wine chip + staff detail suppressed (col 2 already shows customer panel). */}
            <div className="min-w-0 min-h-0 overflow-y-auto">
              {cycle.guide_card ? (
                <GuideCard card={cycle.guide_card} hideWineDetail />
              ) : null}
            </div>
            {/* COL 4 — agent pipeline timeline (full height) */}
            <div className="min-w-0 min-h-0 overflow-y-auto">
              <AgentTimeline events={cycle.agent_timeline} />
            </div>
          </div>
        ) : layout === "duo" ? (
          <div className="grid md:grid-cols-[5fr_4fr] grid-cols-1 gap-3 p-4 flex-1 min-h-0">
            {/* LEFT — video + analysis card stacked */}
            <div className="min-w-0 min-h-0 flex flex-col gap-3">
              <ModalClipPlayer cycleId={cycle.cycle_id} retryClip={retryClip} />
              <div className="min-h-0 overflow-y-auto flex-1">
                {cycle.guide_card ? <GuideCard card={cycle.guide_card} /> : null}
              </div>
            </div>
            {/* RIGHT — agent timeline */}
            <div className="min-w-0 min-h-0 overflow-y-auto">
              <AgentTimeline events={cycle.agent_timeline} />
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-3 p-4 flex-1 min-h-0 overflow-y-auto">
            {cycle.guide_card ? <GuideCard card={cycle.guide_card} /> : null}
            <AgentTimeline events={cycle.agent_timeline} />
          </div>
        )}
      </div>
    </div>
  );
}

function ModalClipPlayer({
  cycleId,
  retryClip,
  fill,
}: {
  cycleId: string;
  retryClip: (id: string) => void;
  /** When true, fill the parent column instead of locking to 16:9 — used in
   *  the tri layout where the left column owns its full height. */
  fill?: boolean;
}) {
  const cycle = useBoothToastStore((s) => s.cycles[cycleId] ?? null);
  if (!cycle) return null;
  const shellClass = fill
    ? "w-full h-full bg-black rounded overflow-hidden flex"
    : "aspect-video bg-black rounded overflow-hidden";
  const placeholderClass = fill
    ? "w-full h-full bg-black/60 rounded border border-dashed border-slate-700 flex flex-col items-center justify-center gap-2"
    : "aspect-video bg-black/60 rounded border border-dashed border-slate-700 flex flex-col items-center justify-center gap-2";
  if (cycle.clip_session) {
    return (
      <div className={shellClass}>
        <HlsPlayer src={cycle.clip_session.url} fit="contain" muted loop />
      </div>
    );
  }
  if (!cycle.guide_card?.clip_start) {
    return null;
  }
  return (
    <div className={placeholderClass}>
      <div className="font-mono text-[11px] text-slate-400 uppercase tracking-widest">
        {cycle.clip_error ? "클립 발급 실패" : "클립 발급 중..."}
      </div>
      {cycle.clip_error && cycle.clip_retry_count < 2 ? (
        <button
          onClick={() => retryClip(cycleId)}
          className="px-3 py-1 rounded bg-panel-accent text-panel-bg font-display text-[11px] font-black uppercase tracking-widest"
        >
          다시 시도
        </button>
      ) : null}
      {cycle.clip_error ? (
        <div className="font-mono text-[10px] text-red-400">{cycle.clip_error.slice(0, 80)}</div>
      ) : null}
    </div>
  );
}
