import { motion } from "framer-motion";
import { QRCodeSVG } from "qrcode.react";

const QR_LINKS = [
  { label: "AWS Summit Seoul", url: "https://aws.amazon.com/events/summits/seoul/" },
  { label: "TwelveLabs Pegasus", url: "https://www.twelvelabs.io/blog/pegasus-1-2" },
  { label: "Amazon Bedrock", url: "https://aws.amazon.com/bedrock/" },
  { label: "Kinesis Video Streams", url: "https://aws.amazon.com/kinesis/video-streams/" },
];

const STATS = [
  { value: "3", label: "Greengrass 컴포넌트" },
  { value: "10", label: "Lambda 함수" },
  { value: "13", label: "CDK 스택" },
  { value: "20+", label: "MQTT 토픽" },
  { value: "184", label: "Dashboard 테스트" },
  { value: "54", label: "Infra 테스트" },
];

export function SlideOutroBody() {
  return (
    <div className="h-full grid grid-cols-[1.2fr_1fr] gap-8">
      <div className="flex flex-col gap-6">
        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          className="space-y-4 max-w-xl"
        >
          <div className="text-cyan-300 font-display text-sm uppercase tracking-[0.4em]">
            Demo Stack · 2026-05-19 기준
          </div>
          <div className="text-slate-200 text-lg leading-relaxed">
            Edge ML과 Cloud LLM/VLM을 결합해 영상에서 즉시 행동 가능한
            인사이트를 만들어내는 하이브리드 아키텍처.
            모든 컴포넌트는 코드와 1:1로 정합성 있게 문서화되어 있습니다.
          </div>
        </motion.div>

        <div className="grid grid-cols-3 gap-3 max-w-xl">
          {STATS.map((s, i) => (
            <motion.div
              key={s.label}
              initial={{ opacity: 0, scale: 0.95 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ delay: 0.1 * (i + 1) }}
              className="rounded-lg border border-slate-700/60 bg-slate-900/40 px-4 py-3"
            >
              <div className="font-display text-3xl font-bold text-white">
                {s.value}
              </div>
              <div className="font-display text-[10px] uppercase tracking-widest text-slate-400 mt-1">
                {s.label}
              </div>
            </motion.div>
          ))}
        </div>

        <div className="mt-auto rounded-md border border-cyan-400/30 bg-cyan-500/10 px-4 py-3 text-[12px] text-cyan-100 font-mono leading-relaxed max-w-xl">
          docs/ — architecture · edge · cloud · dashboard · operations.
          코드와 문서가 어긋나면 코드를 정답으로 두고 문서를 고칩니다.
        </div>
      </div>

      <div className="rounded-xl border border-slate-700/60 bg-slate-900/40 p-5 flex flex-col gap-4">
        <div>
          <div className="font-display text-[10px] uppercase tracking-widest text-slate-400">
            References
          </div>
          <div className="font-display text-xl text-white">참고 링크</div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          {QR_LINKS.map((l, i) => (
            <motion.div
              key={l.label}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ delay: 0.1 * (i + 1) }}
              className="flex flex-col items-center text-center"
            >
              <div className="p-2 bg-white rounded">
                <QRCodeSVG value={l.url} size={92} />
              </div>
              <div className="mt-2 font-display text-xs text-slate-200 leading-tight">
                {l.label}
              </div>
            </motion.div>
          ))}
        </div>

        <div className="mt-auto text-[10.5px] font-mono text-slate-500 leading-relaxed">
          ← → / Space · 슬라이드 이동<br />
          Home / End · 처음 / 끝<br />
          하단 점 · 직접 이동
        </div>
      </div>
    </div>
  );
}
