import { motion } from "framer-motion";
import { Glyph, GlyphPegasus, GlyphCamera, GlyphMlBox } from "../awsGlyphs";

type Kind = "edge" | "ml" | "lambda" | "kvs" | "iot" | "sns" | "bedrock" | "pegasus";
type Step = { label: string; sub: string; kind: Kind };

const STREET_STEPS: Step[] = [
  { label: "RAM ring buffer", sub: "5s 영상 윈도우", kind: "edge" },
  { label: "demo-street-narrator", sub: "Lambda 직접 invoke", kind: "lambda" },
  { label: "KVS GetMedia → mp4", sub: "ts remux on the fly", kind: "kvs" },
  { label: "Pegasus 1.2", sub: "장면을 자연어로 이해", kind: "pegasus" },
  { label: "Bedrock Claude 4.6", sub: "tool use로 narrative 작성", kind: "bedrock" },
  { label: "MQTT narrative", sub: "demo/{thing}/street/narrative", kind: "iot" },
];

const BOOTH_STEPS: Step[] = [
  { label: "wine 이동 감지", sub: "wine.select 1.0.0", kind: "ml" },
  { label: "demo-booth-wine-agent", sub: "Lambda 직접 invoke", kind: "lambda" },
  { label: "KVS 클립", sub: "RAM ring buffer", kind: "kvs" },
  { label: "Pegasus 1.2", sub: "고객 행동 컨텍스트", kind: "pegasus" },
  { label: "Bedrock Claude 4.6", sub: "직원 응대 가이드 생성", kind: "bedrock" },
  { label: "SNS demo-staff-alert", sub: "직원 모바일 알림", kind: "sns" },
];

export function SlideAiBody() {
  return (
    <div className="h-full grid grid-cols-2 gap-5">
      <Pipeline
        title="Street Narrator"
        scenario="FR-01 · 거리 retail · 15초 cadence"
        accent="cyan"
        steps={STREET_STEPS}
      />
      <Pipeline
        title="Booth Wine Agent"
        scenario="FR-02 · 부스 응대 · 이벤트 트리거"
        accent="amber"
        steps={BOOTH_STEPS}
      />
    </div>
  );
}

function Pipeline({
  title,
  scenario,
  accent,
  steps,
}: {
  title: string;
  scenario: string;
  accent: "cyan" | "amber";
  steps: Step[];
}) {
  const ring = {
    cyan: "from-cyan-500/12 border-cyan-400/40",
    amber: "from-amber-500/12 border-amber-400/40",
  }[accent];
  const text = {
    cyan: "text-cyan-300",
    amber: "text-amber-300",
  }[accent];
  const dot = {
    cyan: "bg-cyan-300",
    amber: "bg-amber-300",
  }[accent];

  return (
    <div className={`rounded-xl border bg-gradient-to-b ${ring} to-transparent p-5 flex flex-col gap-4`}>
      <div>
        <div className={`font-display text-[10px] uppercase tracking-widest ${text}`}>
          {scenario}
        </div>
        <div className="font-display text-2xl text-white">{title}</div>
      </div>

      <div className="relative pl-7 mt-1">
        <div className="absolute left-3.5 top-3 bottom-3 w-px bg-slate-700/60" />
        {steps.map((s, i) => (
          <motion.div
            key={s.label}
            initial={{ opacity: 0, x: -8 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: 0.12 * (i + 1) }}
            className="relative flex items-center gap-3 mb-3 last:mb-0"
          >
            <div
              className={`absolute -left-3 w-2.5 h-2.5 rounded-full ${dot} ring-4 ring-slate-900`}
            />
            <StepIcon kind={s.kind} />
            <div className="min-w-0 flex-1">
              <div className="font-display text-[13px] text-slate-100 leading-tight">
                {s.label}
              </div>
              <div className="font-mono text-[10.5px] text-slate-400 leading-tight mt-0.5">
                {s.sub}
              </div>
            </div>
          </motion.div>
        ))}
      </div>
    </div>
  );
}

function StepIcon({ kind }: { kind: Kind }) {
  const SIZE = 36;
  switch (kind) {
    case "edge":
      return <GlyphCamera size={SIZE} />;
    case "ml":
      return <GlyphMlBox size={SIZE} />;
    case "lambda":
      return <Glyph kind="lambda" size={SIZE} />;
    case "kvs":
      return <Glyph kind="kvs" size={SIZE} />;
    case "iot":
      return <Glyph kind="iot" size={SIZE} />;
    case "sns":
      return <Glyph kind="sns" size={SIZE} />;
    case "bedrock":
      return <Glyph kind="bedrock" size={SIZE} />;
    case "pegasus":
      return <GlyphPegasus size={SIZE} />;
  }
}
