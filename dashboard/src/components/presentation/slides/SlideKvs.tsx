import { motion } from "framer-motion";
import { Glyph } from "../awsGlyphs";

const SIGNALING = [
  "nvr-live-street-signaling",
  "nvr-live-booth-signaling",
  "nvr-recorded-street-signaling",
  "nvr-recorded-booth-signaling",
];

const STREAMS = [
  { name: "demo-booth-bar-live", env: "live" },
  { name: "demo-booth-bar-recorded", env: "recorded" },
];

export function SlideKvsBody() {
  return (
    <div className="h-full grid grid-rows-[1fr_auto] gap-4">
      <div className="grid grid-cols-2 gap-5 min-h-0">
        <Card
          tone="cyan"
          eyebrow="저지연 라이브 뷰 · 보존 없음"
          title="WebRTC 시그널링 채널"
          glyph={<Glyph kind="kvs" size={42} />}
        >
          <div className="grid grid-cols-1 gap-2">
            {SIGNALING.map((ch, i) => (
              <motion.div
                key={ch}
                initial={{ opacity: 0, x: -8 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: 0.1 + 0.06 * i }}
                className="rounded border border-cyan-400/30 bg-cyan-500/5 px-3 py-2 flex items-center gap-3"
              >
                <DotPulse />
                <span className="font-mono text-[11px] text-cyan-100 truncate flex-1">
                  {ch}
                </span>
                <span className="font-display text-[9px] uppercase tracking-widest text-cyan-300/70 shrink-0">
                  Master ↔ Viewer
                </span>
              </motion.div>
            ))}
          </div>
        </Card>

        <Card
          tone="violet"
          eyebrow="GetMedia 클립 추출용 · 1시간 보존"
          title="Kinesis Video Stream"
          glyph={<Glyph kind="kvs" size={42} />}
        >
          <div className="grid grid-cols-1 gap-2">
            {STREAMS.map((s, i) => (
              <motion.div
                key={s.name}
                initial={{ opacity: 0, x: -8 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: 0.4 + 0.1 * i }}
                className="rounded border border-violet-400/30 bg-violet-500/5 px-3 py-2 flex items-center gap-3"
              >
                <span className="font-mono text-[10px] uppercase text-violet-300/80 shrink-0">
                  {s.env}
                </span>
                <span className="font-mono text-[11px] text-violet-100 truncate flex-1">
                  {s.name}
                </span>
                <span className="font-display text-[9px] uppercase tracking-widest text-violet-300/70 shrink-0">
                  retain 1h
                </span>
              </motion.div>
            ))}
          </div>

          <div className="mt-2 rounded-md border border-slate-700/60 bg-slate-950/40 p-3">
            <div className="font-display text-[10px] uppercase tracking-widest text-slate-400 mb-1">
              C-01 Zero Persistence
            </div>
            <div className="text-[11.5px] text-slate-300 leading-relaxed">
              KVS Stream은 1시간만 보존. 영상이 영구 저장소(S3, EBS)에 가지 않으며,
              Lambda는 GetMedia로 메모리 버퍼에서 mp4 클립을 만들어 사용 후 즉시 해제합니다.
            </div>
          </div>
        </Card>
      </div>

      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 0.9 }}
        className="rounded-md border border-slate-700/60 bg-slate-900/40 px-4 py-3 text-[12px] text-slate-300 font-mono leading-relaxed"
      >
        대시보드는 <span className="text-cyan-300">amazon-kinesis-video-streams-webrtc</span> SDK로
        VIEWER 등록 → ICE 후보 교환 → MediaStream 수신.
        Lambda는 같은 Stream에서 <span className="text-violet-300">GetMedia + ts→mp4 remux</span>로
        Pegasus에 보낼 클립을 만듭니다.
      </motion.div>
    </div>
  );
}

function Card({
  tone,
  eyebrow,
  title,
  glyph,
  children,
}: {
  tone: "cyan" | "violet";
  eyebrow: string;
  title: string;
  glyph: React.ReactNode;
  children: React.ReactNode;
}) {
  const text = { cyan: "text-cyan-300", violet: "text-violet-300" }[tone];
  return (
    <div className="rounded-xl border border-slate-700/60 bg-slate-900/40 p-5 flex flex-col gap-3">
      <div className="flex items-center gap-3">
        {glyph}
        <div>
          <div className={`font-display text-[10px] uppercase tracking-widest ${text}`}>
            {eyebrow}
          </div>
          <div className="font-display text-xl text-white">{title}</div>
        </div>
      </div>
      {children}
    </div>
  );
}

function DotPulse() {
  return (
    <span className="relative flex h-2 w-2">
      <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-cyan-400 opacity-75" />
      <span className="relative inline-flex rounded-full h-2 w-2 bg-cyan-300" />
    </span>
  );
}
