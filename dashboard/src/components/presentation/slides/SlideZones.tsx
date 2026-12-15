import { motion } from "framer-motion";

export function SlideZonesBody() {
  return (
    <div className="h-full grid grid-cols-[1.15fr_1fr] gap-6">
      <ZoneCanvas />
      <ZoneExplain />
    </div>
  );
}

function ZoneCanvas() {
  return (
    <div className="rounded-xl border border-slate-700/60 bg-slate-900/40 p-5 flex flex-col gap-3">
      <div className="font-display text-[10px] uppercase tracking-widest text-slate-400">
        프레임 좌표 (정규화 0..1) · 부스는 화면 하단
      </div>

      <div className="relative w-full aspect-[16/10] bg-gradient-to-b from-slate-800 to-slate-700 rounded-md overflow-hidden">
        <div className="absolute inset-x-0 top-0 h-[30%] bg-violet-500/15 border-b border-violet-300/40" />
        <div className="absolute inset-x-0 top-[30%] h-[25%] bg-amber-500/15 border-b border-amber-300/40" />
        <div className="absolute inset-x-0 top-[55%] h-[45%] bg-emerald-500/15" />

        <ZoneTag y="3%" tone="violet" code="zone_aware" desc="인식권 (far)" />
        <ZoneTag y="33%" tone="amber" code="zone_approach" desc="접근권 (middle)" />
        <ZoneTag y="58%" tone="emerald" code="zone_engage" desc="응대권 (near)" />

        <div className="absolute inset-x-0 top-[55%] border-t-2 border-dashed border-cyan-300/70" />
        <div className="absolute right-2 top-[51%] -translate-y-full bg-cyan-500/20 border border-cyan-300/60 rounded px-2 py-0.5 font-mono text-[10px] text-cyan-200">
          line_pass y=0.55
        </div>

        <Track from={[10, 10]} to={[85, 85]} delay={0.2} duration={5} id={123} />
        <Track from={[70, 12]} to={[30, 60]} delay={1.4} duration={4.5} id={148} />
        <Track from={[20, 40]} to={[80, 70]} delay={2.6} duration={4.5} id={172} />

        <div className="absolute bottom-1.5 left-1/2 -translate-x-1/2 font-display text-[10px] uppercase tracking-widest text-emerald-300/80 bg-slate-900/60 px-2 py-0.5 rounded">
          ▼ Booth (camera near)
        </div>
      </div>
    </div>
  );
}

function ZoneTag({
  y,
  tone,
  code,
  desc,
}: {
  y: string;
  tone: "violet" | "amber" | "emerald";
  code: string;
  desc: string;
}) {
  const color = {
    violet: "text-violet-200",
    amber: "text-amber-200",
    emerald: "text-emerald-200",
  }[tone];
  return (
    <div className="absolute left-2 font-mono text-[10px] leading-tight" style={{ top: y }}>
      <div className={color}>{code}</div>
      <div className="text-slate-300/70">{desc}</div>
    </div>
  );
}

function Track({
  from,
  to,
  delay,
  duration,
  id,
}: {
  from: [number, number];
  to: [number, number];
  delay: number;
  duration: number;
  id: number;
}) {
  return (
    <motion.div
      className="absolute"
      initial={{ left: `${from[0]}%`, top: `${from[1]}%`, opacity: 0 }}
      animate={{
        left: [`${from[0]}%`, `${to[0]}%`],
        top: [`${from[1]}%`, `${to[1]}%`],
        opacity: [0, 1, 1, 0],
      }}
      transition={{
        duration,
        delay,
        repeat: Infinity,
        repeatDelay: 1,
        times: [0, 0.1, 0.85, 1],
        ease: "linear",
      }}
    >
      <div className="relative -translate-x-1/2 -translate-y-1/2">
        <div className="w-3.5 h-3.5 rounded-full bg-cyan-300 ring-2 ring-cyan-400/40 shadow shadow-cyan-400/30" />
        <div className="absolute -top-3 left-4 font-mono text-[9px] text-cyan-200 whitespace-nowrap">
          tid={id}
        </div>
      </div>
    </motion.div>
  );
}

function ZoneExplain() {
  return (
    <div className="rounded-xl border border-slate-700/60 bg-slate-900/40 p-5 flex flex-col gap-3">
      <div>
        <div className="font-display text-[10px] uppercase tracking-widest text-cyan-300/80">
          ZoneMetrics 1.0.0 · sliding window
        </div>
        <div className="font-display text-xl text-white">60s 윈도우 메트릭</div>
      </div>

      <Metric
        name="entered_60s / passed_through_60s"
        formula="zone_aware는 통과 카운트, 그 외는 진입 카운트"
      />
      <Metric
        name="engagement_rate_60s"
        formula="approach.entered ÷ aware.passed_through"
      />
      <Metric
        name="median_dwell_approach_s"
        formula="approach 완료 dwell의 중앙값 (외란 robust)"
      />
      <Metric
        name="peak_concurrent_60s"
        formula="60s 윈도 동시 active track 최댓값 (de-dup)"
        highlight
      />

      <div className="text-[11px] font-mono text-slate-400 mt-auto leading-relaxed">
        line_pass: y=0.55 가로선. 위↔아래 = l2r / r2l. 프레임마다
        point_in_polygon 으로 zone 판정 후 5초 주기 publish.
      </div>
    </div>
  );
}

function Metric({
  name,
  formula,
  highlight = false,
}: {
  name: string;
  formula: string;
  highlight?: boolean;
}) {
  return (
    <div
      className={
        "rounded-md border px-3 py-2 " +
        (highlight
          ? "border-cyan-400/60 bg-cyan-500/10"
          : "border-slate-700/60 bg-slate-950/30")
      }
    >
      <div className="font-mono text-[11px] text-cyan-200">{name}</div>
      <div className="text-[11px] text-slate-300 mt-0.5">{formula}</div>
    </div>
  );
}
