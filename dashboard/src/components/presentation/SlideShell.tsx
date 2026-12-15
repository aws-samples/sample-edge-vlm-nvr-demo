import { motion, AnimatePresence } from "framer-motion";
import { useEffect, useState, useCallback, type ReactNode } from "react";

export type Slide = {
  id: string;
  title: string;
  subtitle?: string;
  badge?: string;
  body: ReactNode;
};

type Props = {
  slides: Slide[];
};

const TRANSITION = { type: "spring" as const, stiffness: 220, damping: 28 };

export function SlideShell({ slides }: Props) {
  const [index, setIndex] = useState(0);
  const total = slides.length;
  const current = slides[index]!;

  const go = useCallback(
    (delta: number) => {
      setIndex((prev) => {
        const next = prev + delta;
        if (next < 0) return 0;
        if (next >= total) return total - 1;
        return next;
      });
    },
    [total]
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight" || e.key === "PageDown" || e.key === " ") {
        e.preventDefault();
        go(1);
      } else if (e.key === "ArrowLeft" || e.key === "PageUp") {
        e.preventDefault();
        go(-1);
      } else if (e.key === "Home") {
        setIndex(0);
      } else if (e.key === "End") {
        setIndex(total - 1);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, total]);

  return (
    <div className="relative h-full w-full bg-gradient-to-br from-slate-950 via-slate-900 to-slate-950 overflow-hidden text-slate-100">
      <BackgroundGrid />

      <header className="absolute top-0 left-0 right-0 z-20 px-8 py-4 flex items-center justify-between font-display text-[11px] uppercase tracking-[0.25em] text-slate-400">
        <div className="flex items-center gap-3">
          <span className="inline-block w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
          <span>AWS Summit Seoul 2026 · Industry Village</span>
        </div>
        <div>{current.badge ?? `${index + 1} / ${total}`}</div>
      </header>

      <main className="relative z-10 h-full w-full flex items-center justify-center px-12 pt-20 pb-24">
        <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={current.id}
            initial={{ opacity: 0, x: 60 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: -60 }}
            transition={TRANSITION}
            className="w-full h-full max-w-[1400px] flex flex-col gap-6"
          >
            <div className="space-y-2">
              {current.subtitle && (
                <div className="text-[11px] font-display uppercase tracking-[0.3em] text-cyan-300/70">
                  {current.subtitle}
                </div>
              )}
              <h1 className="font-display text-4xl md:text-5xl font-semibold tracking-tight text-white">
                {current.title}
              </h1>
            </div>
            <div className="flex-1 min-h-0">{current.body}</div>
          </motion.div>
        </AnimatePresence>
      </main>

      <footer className="absolute bottom-0 left-0 right-0 z-20 px-8 py-4 flex items-center justify-between gap-4">
        <button
          onClick={() => go(-1)}
          disabled={index === 0}
          className="px-4 py-2 rounded font-display text-xs uppercase tracking-widest border border-slate-700 hover:border-cyan-400 hover:text-cyan-300 disabled:opacity-30 transition"
        >
          ← Prev
        </button>
        <div className="flex-1 flex items-center justify-center gap-2">
          {slides.map((s, i) => (
            <button
              key={s.id}
              onClick={() => setIndex(i)}
              className={
                "h-1.5 rounded-full transition-all " +
                (i === index
                  ? "w-10 bg-cyan-300"
                  : "w-2 bg-slate-700 hover:bg-slate-500")
              }
              aria-label={s.title}
            />
          ))}
        </div>
        <button
          onClick={() => go(1)}
          disabled={index === total - 1}
          className="px-4 py-2 rounded font-display text-xs uppercase tracking-widest border border-slate-700 hover:border-cyan-400 hover:text-cyan-300 disabled:opacity-30 transition"
        >
          Next →
        </button>
      </footer>
    </div>
  );
}

function BackgroundGrid() {
  return (
    <div
      className="pointer-events-none absolute inset-0 opacity-[0.07]"
      style={{
        backgroundImage:
          "linear-gradient(to right, #94a3b8 1px, transparent 1px), linear-gradient(to bottom, #94a3b8 1px, transparent 1px)",
        backgroundSize: "48px 48px",
      }}
    />
  );
}
