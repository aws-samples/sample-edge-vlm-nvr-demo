import { motion } from "framer-motion";
import { useEffect, useState } from "react";

const STAGES: Array<{
  id: string;
  label: string;
  desc: string;
  tone: { ring: string; bg: string; text: string };
}> = [
  { id: "detected",  label: "detected",  desc: "와인 이동 감지",     tone: { ring: "border-slate-400/60", bg: "from-slate-500/30",  text: "text-slate-200" } },
  { id: "observing", label: "observing", desc: "context 수집",       tone: { ring: "border-cyan-400/60",  bg: "from-cyan-500/30",   text: "text-cyan-200" } },
  { id: "uploading", label: "uploading", desc: "KVS 클립 추출",      tone: { ring: "border-cyan-400/60",  bg: "from-cyan-500/30",   text: "text-cyan-200" } },
  { id: "fetching",  label: "fetching",  desc: "Pegasus VLM 호출",   tone: { ring: "border-violet-400/60",bg: "from-violet-500/30", text: "text-violet-200" } },
  { id: "analyzing", label: "analyzing", desc: "Bedrock Claude",     tone: { ring: "border-violet-400/60",bg: "from-violet-500/30", text: "text-violet-200" } },
  { id: "ready",     label: "ready",     desc: "토스트 + 모달",      tone: { ring: "border-emerald-400/60",bg: "from-emerald-500/30",text: "text-emerald-200" } },
];

export function SlideBoothCycleBody() {
  const [active, setActive] = useState(0);
  useEffect(() => {
    const id = setInterval(() => {
      setActive((s) => (s + 1) % (STAGES.length + 1));
    }, 1500);
    return () => clearInterval(id);
  }, []);

  return (
    <div className="h-full grid grid-cols-[1.4fr_1fr] gap-6">
      <div className="rounded-xl border border-slate-700/60 bg-slate-900/40 p-5 flex flex-col gap-5">
        <div>
          <div className="font-display text-[10px] uppercase tracking-widest text-amber-300/80">
            useBoothToastStore · cycle state machine
          </div>
          <div className="font-display text-xl text-white">부스 응대 사이클</div>
        </div>

        <div className="flex-1 flex items-center">
          <div className="w-full grid grid-cols-6 gap-2.5">
            {STAGES.map((s, i) => {
              const isActive = active === i;
              const isPast = active > i && active < STAGES.length;
              return (
                <motion.div
                  key={s.id}
                  animate={{
                    scale: isActive ? 1.05 : 1,
                    opacity: isActive ? 1 : isPast ? 0.7 : 0.45,
                  }}
                  transition={{ duration: 0.35 }}
                  className={
                    "rounded-lg border bg-gradient-to-b to-transparent p-3 text-center min-w-0 " +
                    (isActive
                      ? `${s.tone.ring} ${s.tone.bg}`
                      : "border-slate-700/60 from-slate-800/30")
                  }
                >
                  <div className="font-mono text-[9px] text-slate-400">{i + 1}</div>
                  <div className={`font-display text-[13px] mt-0.5 ${isActive ? s.tone.text : "text-white"}`}>
                    {s.label}
                  </div>
                  <div className="text-[10.5px] text-slate-300 mt-1 leading-tight">
                    {s.desc}
                  </div>
                </motion.div>
              );
            })}
          </div>
        </div>

        <div className="rounded-md border border-slate-700/60 bg-slate-950/40 p-4">
          <div className="font-display text-[10px] uppercase tracking-widest text-slate-400 mb-2">
            invariant · single in-flight cycle
          </div>
          <p className="text-[11.5px] text-slate-300 leading-relaxed">
            새 이벤트가 들어오면 진행 중인 사이클을 supersede합니다. 토스트는
            라우트와 무관하게 글로벌로 마운트되며, sonner Toaster는
            <span className="font-mono text-cyan-300">{` <App> `}</span>
            바깥에 떠 있어 페이지 전환에도 끊기지 않습니다.
          </p>
        </div>
      </div>

      <div className="rounded-xl border border-slate-700/60 bg-slate-900/40 p-5 flex flex-col gap-3">
        <div>
          <div className="font-display text-[10px] uppercase tracking-widest text-slate-400">
            UX 책임 분리
          </div>
          <div className="font-display text-xl text-white">
            5개 컴포넌트
          </div>
        </div>
        <Resp name="useBoothToastStore" desc="cycle state machine + sonner emit" />
        <Resp name="BoothEventModal" desc="글로벌 모달 · ESC/backdrop · a11y" />
        <Resp name="GuideCard" desc="응대 가이드 (직원용)" />
        <Resp name="AgentTimeline" desc="LLM 추론 단계 시각화" />
        <Resp name="CycleProgress" desc="6단계 진행 막대" />

        <div className="mt-auto rounded-md border border-amber-400/40 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-100 font-mono leading-relaxed">
          URL-scoped 필터: /live → LIVE 토픽만, /recorded → REC 토픽만 emit.
        </div>
      </div>
    </div>
  );
}

function Resp({ name, desc }: { name: string; desc: string }) {
  return (
    <div className="rounded-md border border-slate-700/60 bg-slate-950/30 px-3 py-2">
      <div className="font-mono text-[11px] text-cyan-200">{name}</div>
      <div className="text-[11px] text-slate-300 mt-0.5">{desc}</div>
    </div>
  );
}
