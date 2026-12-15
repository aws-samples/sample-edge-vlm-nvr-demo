import { motion } from "framer-motion";

export function SlideTitleBody() {
  return (
    <div className="h-full grid grid-cols-1 md:grid-cols-[1.2fr_1fr] gap-10 items-center">
      <div className="space-y-7">
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.1 }}
          className="text-cyan-300 font-display text-sm uppercase tracking-[0.4em]"
        >
          Hybrid Edge-Cloud Realtime Vision
        </motion.div>

        <motion.p
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.2 }}
          className="text-slate-300 text-lg leading-relaxed max-w-xl"
        >
          PoE 카메라가 보낸 영상을 NVR에서 Edge ML로 분석하고,
          AWS Cloud의 VLM·LLM 파이프라인으로 자연어 인사이트를 만들어
          현장에 바로 전달합니다.
        </motion.p>

        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.3 }}
          className="grid grid-cols-2 gap-3 max-w-xl"
        >
          <Stat label="Edge ML" value="YOLO11l + ByteTrack" />
          <Stat label="Cloud VLM" value="Pegasus 1.2 + Claude 4.6" />
          <Stat label="런타임" value="Greengrass v2 + AWS CDK" />
          <Stat label="제약" value="Zero Persistence (C-01)" />
        </motion.div>
      </div>

      <div className="relative h-full flex items-center justify-center">
        <motion.div
          initial={{ scale: 0.85, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          transition={{ delay: 0.2, duration: 0.8 }}
          className="relative w-72 h-72"
        >
          <PulseRing delay={0} />
          <PulseRing delay={0.7} />
          <PulseRing delay={1.4} />
          <div className="absolute inset-0 flex items-center justify-center">
            <div className="bg-cyan-500/15 border-2 border-cyan-400 rounded-full w-44 h-44 flex flex-col items-center justify-center text-center backdrop-blur">
              <div className="text-cyan-300 font-display text-[10px] uppercase tracking-[0.3em]">
                Vision Demo
              </div>
              <div className="font-display text-4xl font-bold text-white mt-1 leading-none">
                4
              </div>
              <div className="text-slate-300 text-xs mt-1">시나리오</div>
            </div>
          </div>
        </motion.div>
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-md border border-slate-700/60 bg-slate-900/40 px-4 py-3">
      <div className="font-display text-[10px] uppercase tracking-widest text-slate-500">
        {label}
      </div>
      <div className="font-display text-sm text-slate-100 mt-1">{value}</div>
    </div>
  );
}

function PulseRing({ delay }: { delay: number }) {
  return (
    <motion.div
      className="absolute inset-0 rounded-full border-2 border-cyan-400"
      initial={{ scale: 0.6, opacity: 0.6 }}
      animate={{ scale: 1.6, opacity: 0 }}
      transition={{ duration: 2.4, repeat: Infinity, delay, ease: "easeOut" }}
    />
  );
}
