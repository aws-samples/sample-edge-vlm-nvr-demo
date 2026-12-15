import { motion } from "framer-motion";

const CONSTRAINTS = [
  {
    code: "C-01",
    title: "Zero Persistence",
    rule: "영상은 절대 영구 저장소에 기록하지 않는다",
    bullets: [
      "RAM ring buffer만 사용 (street.analyze · wine.select)",
      "KVS DataRetentionInHours = 1 (최소값)",
      "Lambda GetMedia → 메모리 버퍼 → 즉시 해제",
    ],
    accent: "cyan",
  },
  {
    code: "C-02",
    title: "AWS-First",
    rule: "AWS 서비스 우선 · 외부 API는 명시 예외만",
    bullets: [
      "필수: Greengrass · KVS · Bedrock · Lambda · SNS · DynamoDB",
      "외부 예외 1개: TwelveLabs Pegasus 1.2 (VLM)",
      "그 외 모든 LLM은 Bedrock Claude 4.6",
    ],
    accent: "violet",
  },
  {
    code: "C-03",
    title: "오프라인 동작",
    rule: "불안정 네트워크에서도 Edge ML은 독립 동작",
    bullets: [
      "Edge YOLO + ByteTrack은 네트워크 끊겨도 계속 실행",
      "Cloud 통신 실패 시 로컬 큐 + 지수 백오프 (1s→30s)",
      "재연결 시 FIFO 드레인으로 순서 보장",
    ],
    accent: "emerald",
  },
  {
    code: "C-04",
    title: "데모 안정성 우선",
    rule: "안정성 > 기능 — 데모 중 절대 실패 금지",
    bullets: [
      "FR-03 절도 의도는 수동 트리거 (오탐 방지)",
      "FR-04 사전 녹화 영상 루핑 (네트워크 단절 대비)",
      "대시보드에 데모 모드 토글 (목 데이터 전환)",
    ],
    accent: "amber",
  },
];

export function SlideConstraintsBody() {
  return (
    <div className="grid grid-cols-2 gap-5 h-full">
      {CONSTRAINTS.map((c, i) => (
        <Card key={c.code} {...c} delay={0.1 * (i + 1)} />
      ))}
    </div>
  );
}

function Card({
  code,
  title,
  rule,
  bullets,
  accent,
  delay,
}: typeof CONSTRAINTS[number] & { delay: number }) {
  const ring = {
    cyan: "from-cyan-500/15 border-cyan-400/40",
    violet: "from-violet-500/15 border-violet-400/40",
    emerald: "from-emerald-500/15 border-emerald-400/40",
    amber: "from-amber-500/15 border-amber-400/40",
  }[accent as "cyan" | "violet" | "emerald" | "amber"];
  const tag = {
    cyan: "text-cyan-200",
    violet: "text-violet-200",
    emerald: "text-emerald-200",
    amber: "text-amber-200",
  }[accent as "cyan" | "violet" | "emerald" | "amber"];

  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay }}
      className={`rounded-xl border bg-gradient-to-br ${ring} to-transparent p-6 flex flex-col gap-3`}
    >
      <div className="flex items-baseline gap-3">
        <span className={`font-display text-[11px] uppercase tracking-widest bg-slate-950/60 rounded px-2 py-0.5 ${tag}`}>
          {code}
        </span>
        <h3 className="font-display text-xl text-white">{title}</h3>
      </div>
      <p className="text-[12.5px] text-slate-300 leading-relaxed font-mono">
        {rule}
      </p>
      <ul className="space-y-1.5 mt-1">
        {bullets.map((b) => (
          <li key={b} className="text-[12.5px] text-slate-200 leading-snug flex items-start gap-2">
            <span className="text-cyan-400 mt-0.5 shrink-0">▸</span>
            <span>{b}</span>
          </li>
        ))}
      </ul>
    </motion.div>
  );
}
