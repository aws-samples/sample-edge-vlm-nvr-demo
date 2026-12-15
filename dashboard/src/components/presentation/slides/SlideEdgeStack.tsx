import { motion } from "framer-motion";
import { Glyph } from "../awsGlyphs";

const COMPONENTS = [
  {
    name: "com.demo.nvr.street.analyze",
    version: "1.0.0",
    role: "거리 retail vision",
    glyph: "greengrass" as const,
    accent: "cyan",
    bullets: [
      "RTSP capture · YOLO11l + ByteTrack 추적",
      "ZoneMetrics 60s 윈도우 (5초 publish)",
      "WebRTC MASTER로 대시보드 송출",
      "raw frame snapshot S3 (300s) — admin Zones",
    ],
  },
  {
    name: "com.demo.wine.select",
    version: "1.0.0",
    role: "부스 와인 응대",
    glyph: "greengrass" as const,
    accent: "amber",
    bullets: [
      "capture · inference · relay 3-thread 분리",
      "와인 이동 감지 → RAM ring buffer 클립",
      "demo-booth-wine-agent로 직접 Lambda invoke",
      "WebRTC bbox 베이크인 · hybrid 30 fps",
    ],
  },
  {
    name: "com.demo.nvr.kvs.producer",
    version: "1.0.0",
    role: "KVS 스트림 송출",
    glyph: "kvs" as const,
    accent: "violet",
    bullets: [
      "AWS KVS Producer SDK + GStreamer kvssink",
      "IoT Role Alias mTLS (TES Role)",
      "1시간 retention 스트림 — booth 시나리오용",
      "lifecycle: live=FINISHED · recorded=RUNNING",
    ],
  },
];

export function SlideEdgeStackBody() {
  return (
    <div className="h-full flex flex-col gap-4">
      <div className="grid grid-cols-3 gap-4 flex-1 min-h-0">
        {COMPONENTS.map((c, i) => (
          <Card key={c.name} comp={c} delay={0.1 * (i + 1)} />
        ))}
      </div>

      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 0.6 }}
        className="rounded-md border border-slate-700/60 bg-slate-900/40 px-4 py-3 text-[12px] text-slate-300 font-mono leading-relaxed"
      >
        <span className="text-cyan-300">nvr-live</span> · <span className="text-cyan-300">nvr-recorded</span> 두 디바이스 모두 같은 버전 핀.
        그룹 deployment(<span className="text-amber-300">demo-nvr-group-street-1.0.0</span>)로
        한 번에 배포되며, thing-level deployment에서 디바이스별 환경이 머지됩니다.
      </motion.div>
    </div>
  );
}

type Comp = (typeof COMPONENTS)[number];

function Card({ comp, delay }: { comp: Comp; delay: number }) {
  const ring = {
    cyan: "border-cyan-400/40 from-cyan-500/12",
    amber: "border-amber-400/40 from-amber-500/12",
    violet: "border-violet-400/40 from-violet-500/12",
  }[comp.accent as "cyan" | "amber" | "violet"];

  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay }}
      className={`rounded-xl border bg-gradient-to-b ${ring} to-transparent p-5 flex flex-col gap-4`}
    >
      <div className="flex items-start gap-3">
        <Glyph kind={comp.glyph} size={42} />
        <div className="min-w-0 flex-1">
          <div className="font-mono text-[11px] text-slate-400 truncate">
            {comp.name}
          </div>
          <div className="font-display text-2xl text-white leading-tight mt-0.5">
            v{comp.version}
          </div>
          <div className="font-display text-sm text-slate-300 mt-0.5">
            {comp.role}
          </div>
        </div>
      </div>

      <ul className="space-y-1.5 mt-1">
        {comp.bullets.map((b) => (
          <li key={b} className="flex items-start gap-2 text-[12px] text-slate-200 leading-snug">
            <span className="text-cyan-400 shrink-0 mt-0.5">▸</span>
            <span>{b}</span>
          </li>
        ))}
      </ul>
    </motion.div>
  );
}
