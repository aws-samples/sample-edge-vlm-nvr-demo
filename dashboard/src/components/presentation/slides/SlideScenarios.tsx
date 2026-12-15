import { motion } from "framer-motion";

const SCENARIOS = [
  {
    id: "FR-01",
    label: "거리 retail vision (Live A)",
    headline: "통행 → 인식 → 접근 → 응대 funnel",
    desc: "ZoneMetrics 60s 윈도우로 영역 occupancy를 산출하고, 매 15초 Pegasus narrative를 만들어 거리 retail 인사이트를 제공합니다.",
    badges: ["zone_metrics 5s", "narrative 15s"],
    accent: "cyan",
  },
  {
    id: "FR-02",
    label: "부스 와인 응대 (Live B)",
    headline: "와인 이동 감지 → 직원 응대 가이드",
    desc: "와인 이동을 트리거로 KVS 클립을 RAM ring buffer에서 잘라 booth_wine_agent로 직접 invoke. Pegasus + Claude가 응대 권장을 생성합니다.",
    badges: ["wine.select 1.0.0", "Direct Lambda invoke"],
    accent: "amber",
  },
  {
    id: "FR-03",
    label: "사전 녹화 (Pre-recorded)",
    headline: "동일 파이프라인 · 데모 안정성 우선",
    desc: "nvr-recorded thing이 같은 컴포넌트 버전으로 사전 녹화 영상을 구동합니다. 네트워크 단절 대비 루핑 + 폴백 보장.",
    badges: ["nvr-recorded", "C-04 안정성"],
    accent: "emerald",
  },
];

export function SlideScenariosBody() {
  return (
    <div className="grid grid-cols-2 gap-5 h-full">
      {SCENARIOS.map((s, i) => (
        <Card key={s.id} {...s} delay={0.1 + i * 0.1} />
      ))}
    </div>
  );
}

function Card({
  id,
  label,
  headline,
  desc,
  badges,
  accent,
  delay,
}: typeof SCENARIOS[number] & { delay: number }) {
  const ring = {
    cyan: "border-cyan-400/40 from-cyan-500/15",
    amber: "border-amber-400/40 from-amber-500/15",
    violet: "border-violet-400/40 from-violet-500/15",
    emerald: "border-emerald-400/40 from-emerald-500/15",
  }[accent];
  const tagText = {
    cyan: "text-cyan-200",
    amber: "text-amber-200",
    violet: "text-violet-200",
    emerald: "text-emerald-200",
  }[accent];
  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay }}
      className={`rounded-xl border bg-gradient-to-br ${ring} to-transparent p-6 flex flex-col gap-3`}
    >
      <div className="flex items-baseline gap-3">
        <span className={`font-display text-[10px] uppercase tracking-widest bg-slate-950/60 rounded px-2 py-0.5 ${tagText}`}>
          {id}
        </span>
        <h3 className="font-display text-xl text-white">{label}</h3>
      </div>

      <div className="font-display text-base text-slate-100">{headline}</div>
      <p className="text-slate-300 text-sm leading-relaxed">{desc}</p>

      <div className="flex flex-wrap gap-2 mt-auto">
        {badges.map((b) => (
          <span
            key={b}
            className="font-mono text-[11px] text-slate-200/85 bg-slate-950/50 border border-slate-700/40 rounded px-2 py-1"
          >
            {b}
          </span>
        ))}
      </div>
    </motion.div>
  );
}
