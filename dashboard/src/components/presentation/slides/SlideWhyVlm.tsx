import { motion } from "framer-motion";
import { useEffect, useState } from "react";
import {
  GlyphMlBox,
  GlyphVlmBrain,
  GlyphCamera,
  Glyph,
} from "../awsGlyphs";

export function SlideWhyVlmBody() {
  return (
    <div className="h-full grid grid-cols-2 gap-6">
      <ClassicMlPane />
      <VlmPane />
    </div>
  );
}

function ClassicMlPane() {
  return (
    <motion.div
      initial={{ opacity: 0, x: -20 }}
      animate={{ opacity: 1, x: 0 }}
      className="rounded-xl border border-slate-700/60 bg-gradient-to-b from-slate-800/40 to-transparent p-5 flex flex-col gap-4"
    >
      <div>
        <div className="font-display text-[10px] uppercase tracking-widest text-slate-400">
          기존 카메라 + NVR + 전통 ML
        </div>
        <div className="font-display text-2xl text-white">
          숫자만 세는 시스템
        </div>
      </div>

      <div className="flex items-center gap-3">
        <GlyphCamera size={48} />
        <span className="font-mono text-xs text-slate-400">→</span>
        <GlyphMlBox size={48} />
      </div>

      <FrameMock variant="classic" />

      <div className="space-y-2">
        <Bullet text="bbox 좌표만 추출 (사람=N명, 차량=N대)" tone="muted" />
        <Bullet text="라인 카운팅 / 영역 카운팅이 한계" tone="muted" />
        <Bullet text="'왜' / '어떤 행동인지' 알 수 없음" tone="muted" />
        <Bullet text="이상 행동은 룰베이스 → 오탐 폭증" tone="muted" />
      </div>

      <div className="mt-auto rounded-md border border-slate-700/60 bg-slate-950/40 px-3 py-2 font-mono text-[11px] text-slate-400 leading-relaxed">
        결과: <span className="text-slate-200">"오후 3시에 12명 입장"</span> —
        그 이상의 인사이트는 운영자가 직접 영상을 다시 봐야 합니다.
      </div>
    </motion.div>
  );
}

function VlmPane() {
  return (
    <motion.div
      initial={{ opacity: 0, x: 20 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ delay: 0.2 }}
      className="rounded-xl border border-fuchsia-400/40 bg-gradient-to-b from-fuchsia-500/15 via-violet-500/10 to-transparent p-5 flex flex-col gap-4"
    >
      <div>
        <div className="font-display text-[10px] uppercase tracking-widest text-fuchsia-300/80">
          Cloud + VLM + LLM
        </div>
        <div className="font-display text-2xl text-white">
          맥락을 읽는 시스템
        </div>
      </div>

      <div className="flex items-center gap-3">
        <GlyphCamera size={48} />
        <span className="font-mono text-xs text-fuchsia-300">→</span>
        <GlyphVlmBrain size={48} />
        <span className="font-mono text-xs text-fuchsia-300">+</span>
        <Glyph kind="bedrock" size={48} />
      </div>

      <FrameMock variant="vlm" />

      <div className="space-y-2">
        <Bullet text="장면 전체를 자연어로 이해 (Pegasus 1.2)" tone="vlm" />
        <Bullet text="복합 행동 추론 (Bedrock Claude 4.6 + tool use)" tone="vlm" />
        <Bullet text="가설 → 근거 → 결론 자동 narrative" tone="vlm" />
        <Bullet text="현장 운영자에게 '왜'와 '무엇을' 동시 전달" tone="vlm" />
      </div>

      <div className="mt-auto rounded-md border border-fuchsia-400/40 bg-fuchsia-500/10 px-3 py-2 font-mono text-[11px] text-fuchsia-100 leading-relaxed">
        결과: <span className="text-white">"3분간 부스 앞을 살피던 손님이
        와인 라벨을 가까이 보고 있습니다 — 응대 권장"</span>
      </div>
    </motion.div>
  );
}

function Bullet({ text, tone }: { text: string; tone: "muted" | "vlm" }) {
  return (
    <div className="flex items-start gap-2">
      <span
        className={
          "mt-0.5 shrink-0 " +
          (tone === "vlm" ? "text-fuchsia-300" : "text-slate-500")
        }
      >
        ▸
      </span>
      <span
        className={
          "text-[12px] leading-snug " +
          (tone === "vlm" ? "text-slate-100" : "text-slate-400")
        }
      >
        {text}
      </span>
    </div>
  );
}

function FrameMock({ variant }: { variant: "classic" | "vlm" }) {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setTick((t) => t + 1), 1500);
    return () => clearInterval(id);
  }, []);

  return (
    <div className="relative w-full aspect-[16/9] rounded-md overflow-hidden bg-gradient-to-b from-slate-700 to-slate-800">
      {/* 가짜 영상 그리드 */}
      <div className="absolute inset-0 opacity-30" style={{
        backgroundImage:
          "linear-gradient(0deg, rgba(15,23,42,0.6), rgba(15,23,42,0.2))",
      }} />
      {variant === "classic" ? (
        <>
          {/* bbox 두 개 */}
          <motion.div
            className="absolute border-2 border-cyan-400 rounded"
            style={{ left: "20%", top: "30%", width: "18%", height: "55%" }}
            animate={{ x: [0, 6, 0], y: [0, 2, 0] }}
            transition={{ duration: 3, repeat: Infinity }}
          />
          <span className="absolute font-mono text-[9px] bg-cyan-500/40 text-white px-1 rounded" style={{ left: "20%", top: "26%" }}>
            person 0.92
          </span>
          <motion.div
            className="absolute border-2 border-cyan-400 rounded"
            style={{ left: "55%", top: "40%", width: "20%", height: "50%" }}
            animate={{ x: [0, -4, 0] }}
            transition={{ duration: 2.6, repeat: Infinity }}
          />
          <span className="absolute font-mono text-[9px] bg-cyan-500/40 text-white px-1 rounded" style={{ left: "55%", top: "36%" }}>
            person 0.88
          </span>
          <div className="absolute bottom-1 right-1 font-mono text-[9px] text-cyan-200 bg-slate-950/60 px-1.5 py-0.5 rounded">
            count = 2
          </div>
        </>
      ) : (
        <>
          {/* zone overlay */}
          <div className="absolute inset-x-0 top-0 h-[30%] bg-violet-500/20 border-b border-violet-300/40" />
          <div className="absolute inset-x-0 top-[30%] h-[25%] bg-amber-500/15 border-b border-amber-300/40" />
          <div className="absolute inset-x-0 top-[55%] h-[45%] bg-emerald-500/15" />
          <motion.div
            className="absolute w-3 h-3 rounded-full bg-cyan-300 ring-2 ring-cyan-400/60"
            animate={{
              left: ["18%", "32%", "52%", "68%"],
              top: ["18%", "40%", "62%", "78%"],
            }}
            transition={{ duration: 6, repeat: Infinity, ease: "linear" }}
          />
          {/* 자연어 narrative bubble */}
          <motion.div
            key={tick}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            className="absolute bottom-1.5 left-1.5 right-1.5 bg-fuchsia-500/30 border border-fuchsia-300/60 rounded px-2 py-1 font-mono text-[10px] text-white leading-tight backdrop-blur"
          >
            "손님이 와인 라벨을 들여다보고 있습니다 — engagement_rate ↑"
          </motion.div>
        </>
      )}
    </div>
  );
}
