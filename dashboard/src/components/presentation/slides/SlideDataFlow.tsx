import { motion } from "framer-motion";

// 3 갈래 파이프라인을 한 SVG에 그려서 화살표/박스 좌표가 항상 정확히
// 일치하도록 합니다. 각 lane의 step은 5개로 통일.
const VW = 1500;
const VH = 720;

const LANES: Array<{
  y: number;
  label: string;
  desc: string;
  tone: { stroke: string; fill: string; pulse: string; text: string };
  steps: Array<{ label: string; sub: string }>;
}> = [
  {
    y: 130,
    label: "Frame path",
    desc: "RAM only · Edge에서만 처리 · 영상 비저장",
    tone: { stroke: "#22D3EE", fill: "#22D3EE15", pulse: "#22D3EE", text: "#22D3EE" },
    steps: [
      { label: "RTSP", sub: "PoE Camera" },
      { label: "rtsp_capture", sub: "OpenCV / FFmpeg" },
      { label: "YOLO + ByteTrack", sub: "GPU inference" },
      { label: "RAM ring buffer", sub: "12s headroom" },
      { label: "WebRTC MASTER", sub: "Dashboard viewer" },
    ],
  },
  {
    y: 340,
    label: "Metric path",
    desc: "5초 주기 · 60s 윈도우 메트릭만 IoT MQTT로 송출",
    tone: { stroke: "#A78BFA", fill: "#A78BFA15", pulse: "#A78BFA", text: "#A78BFA" },
    steps: [
      { label: "ZoneMetrics", sub: "60s window" },
      { label: "snapshot()", sub: "JSON payload" },
      { label: "IoT MQTT", sub: "demo/{thing}/street/zone_metrics" },
      { label: "MqttProvider", sub: "토픽 라우터" },
      { label: "BoothInsightBand", sub: "KPI cards" },
    ],
  },
  {
    y: 550,
    label: "Narrative path",
    desc: "15초 주기 · Pegasus + Bedrock으로 자연어 인사이트 생성",
    tone: { stroke: "#34D399", fill: "#34D39915", pulse: "#34D399", text: "#34D399" },
    steps: [
      { label: "ring buffer 클립", sub: "fMP4 5초" },
      { label: "demo-street-narrator", sub: "Lambda invoke" },
      { label: "vlm_gateway", sub: "Pegasus/Claude 라우팅" },
      { label: "MQTT narrative", sub: "demo/{thing}/street/narrative" },
      { label: "InsightHistoryFeed", sub: "스트리밍 텍스트" },
    ],
  },
];

const PAD_X = 60;
const STEP_W = 248;
const STEP_H = 56;
const STEP_GAP = 36;

export function SlideDataFlowBody() {
  return (
    <div className="h-full flex items-center justify-center">
      <svg
        viewBox={`0 0 ${VW} ${VH}`}
        className="w-full h-full"
        preserveAspectRatio="xMidYMid meet"
      >
        <defs>
          <style>
            {`
              .lbl-bd { fill:#F8FAFC; font:600 13px ui-sans-serif,system-ui; }
              .sm     { fill:#94A3B8; font:11px ui-monospace,Menlo,monospace; }
              .lane-h { font:600 12px ui-sans-serif,system-ui; letter-spacing:.18em; text-transform:uppercase; }
              .lane-d { fill:#94A3B8; font:12px ui-sans-serif,system-ui; }
            `}
          </style>
        </defs>

        {LANES.map((lane, li) => (
          <Lane key={lane.label} lane={lane} li={li} />
        ))}
      </svg>
    </div>
  );
}

function Lane({
  lane,
  li,
}: {
  lane: (typeof LANES)[number];
  li: number;
}) {
  const { y, label, desc, tone, steps } = lane;
  const totalSteps = steps.length;

  return (
    <g>
      {/* Lane 헤더 */}
      <text x={PAD_X} y={y - 36} className="lane-h" fill={tone.text}>
        {label}
      </text>
      <text x={PAD_X} y={y - 18} className="lane-d">
        {desc}
      </text>

      {/* Lane background line */}
      <line
        x1={PAD_X}
        y1={y + STEP_H / 2}
        x2={PAD_X + totalSteps * (STEP_W + STEP_GAP) - STEP_GAP}
        y2={y + STEP_H / 2}
        stroke={tone.stroke}
        strokeOpacity="0.25"
        strokeWidth="1"
        strokeDasharray="2 4"
      />

      {steps.map((s, i) => {
        const x = PAD_X + i * (STEP_W + STEP_GAP);
        return (
          <motion.g
            key={s.label}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.4 * li + 0.1 * i, duration: 0.4 }}
          >
            <rect
              x={x}
              y={y}
              width={STEP_W}
              height={STEP_H}
              rx="8"
              fill={tone.fill}
              stroke={tone.stroke}
              strokeOpacity="0.6"
              strokeWidth="1.4"
            />
            <text x={x + 14} y={y + 22} className="lbl-bd">
              {s.label}
            </text>
            <text x={x + 14} y={y + 42} className="sm">
              {s.sub}
            </text>
          </motion.g>
        );
      })}

      {/* 펄스 도트 */}
      <motion.circle
        r="5"
        fill={tone.pulse}
        initial={{
          cx: PAD_X + STEP_W / 2,
          cy: y + STEP_H / 2,
          opacity: 0,
        }}
        animate={{
          cx: steps.map((_, i) => PAD_X + i * (STEP_W + STEP_GAP) + STEP_W / 2),
          cy: y + STEP_H / 2,
          opacity: [0, 1, 1, 1, 1, 0],
        }}
        transition={{
          duration: 4,
          delay: 0.8 + 0.3 * li,
          repeat: Infinity,
          repeatDelay: 1.5,
          times: [0, 0.05, 0.4, 0.7, 0.95, 1],
          ease: "linear",
        }}
      />
    </g>
  );
}
