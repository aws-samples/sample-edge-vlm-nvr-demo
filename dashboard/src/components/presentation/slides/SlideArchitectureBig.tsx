import { motion } from "framer-motion";

// /tmp/aws-summit-demo-final-detailed.html 패턴을 따라 모든 박스/텍스트/
// 화살표를 같은 SVG 좌표계에서 그립니다. AWS 아이콘은 <image>로 SVG 안에
// 임베드해 좌표가 어긋나지 않게 합니다.
const VW = 1700;
const VH = 880;

const ICON = (k: string) => `/aws-icons/${k}.svg`;

export function SlideArchitectureBigBody() {
  return (
    <div className="relative h-full w-full flex items-center justify-center">
      <svg
        viewBox={`0 0 ${VW} ${VH}`}
        className="w-full h-full"
        preserveAspectRatio="xMidYMid meet"
      >
        <defs>
          <marker id="ah-edge" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto">
            <path d="M0,0 L0,6 L8,3z" fill="#22D3EE" />
          </marker>
          <marker id="ah-cloud" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto">
            <path d="M0,0 L0,6 L8,3z" fill="#A78BFA" />
          </marker>
          <marker id="ah-out" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto">
            <path d="M0,0 L0,6 L8,3z" fill="#34D399" />
          </marker>
          <marker id="ah-mqtt" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto">
            <path d="M0,0 L0,6 L8,3z" fill="#F472B6" />
          </marker>
          <style>
            {`
              .col { fill:#67E8F9; font:600 13px ui-sans-serif,system-ui; letter-spacing:.18em; }
              .col-violet { fill:#C4B5FD; }
              .col-emerald { fill:#6EE7B7; }
              .lbl-bd { fill:#F8FAFC; font:600 14px ui-sans-serif,system-ui; }
              .lbl    { fill:#E2E8F0; font:13px ui-sans-serif,system-ui; }
              .sm     { fill:#94A3B8; font:11px ui-monospace,Menlo,monospace; }
              .tt     { fill:#64748B; font:10.5px ui-monospace,Menlo,monospace; }
              .b      { fill:#0F172A; stroke:#334155; stroke-width:1.2; }
              .b-edge { stroke:#22D3EE88; }
              .b-cloud { stroke:#A78BFA88; }
              .b-cloud-ai { stroke:#E879F988; }
              .b-out  { stroke:#34D39988; }
              .e-edge { stroke:#22D3EE; stroke-width:1.6; fill:none; marker-end:url(#ah-edge); }
              .e-cloud{ stroke:#A78BFA; stroke-width:1.6; fill:none; marker-end:url(#ah-cloud); stroke-dasharray:5 4; }
              .e-out  { stroke:#34D399; stroke-width:1.6; fill:none; marker-end:url(#ah-out); }
              .e-mqtt { stroke:#F472B6; stroke-width:1.4; fill:none; marker-end:url(#ah-mqtt); stroke-dasharray:3 4; }
              .zone-bg { fill-opacity:0.04; stroke-opacity:0.30; }
            `}
          </style>
        </defs>

        {/* 영역 배경 */}
        <rect x="20" y="40" width="380" height="780" rx="14" className="zone-bg" fill="#22D3EE" stroke="#22D3EE" />
        <rect x="420" y="40" width="780" height="780" rx="14" className="zone-bg" fill="#A78BFA" stroke="#A78BFA" />
        <rect x="1220" y="40" width="460" height="780" rx="14" className="zone-bg" fill="#34D399" stroke="#34D399" />

        {/* 컬럼 헤더 */}
        <text x="40" y="78" className="col">EDGE · NVR / ON-PREM</text>
        <text x="440" y="78" className="col col-violet">AWS CLOUD · AP-NORTHEAST-2</text>
        <text x="1240" y="78" className="col col-emerald">CONSUMERS</text>

        {/* ────────── EDGE 박스들 ────────── */}
        <Box x={50} y={110} w={340} h={90} stroke="b-edge" delay={0.05}>
          <NodeText x={50 + 14} y={110 + 30} title="PoE Camera" sub="RTSP H.264 · 1080p" />
        </Box>
        <Box x={50} y={220} w={340} h={90} stroke="b-edge" delay={0.10}>
          <NodeText x={50 + 14} y={220 + 30} title="NVR Host (GPU)" sub="Greengrass v2 Core · ap-northeast-2" />
        </Box>

        {/* Edge 컴포넌트 — 큰 박스로 묶음 */}
        <rect x={50} y={340} width={340} height={460} rx="10" className="b b-edge" />
        <text x={64} y={364} className="lbl-bd">com.demo.nvr.street.analyze 1.0.0</text>
        <text x={64} y={384} className="sm">com.demo.wine.select 1.0.0 · kvs.producer 1.0.0</text>

        <SubBox x={64} y={400} w={312} h={70}>
          <text x={64 + 12} y={400 + 24} className="lbl">① RTSP capture</text>
          <text x={64 + 12} y={400 + 44} className="sm">cv2.VideoCapture(rtsp_url, FFMPEG)</text>
          <text x={64 + 12} y={400 + 60} className="tt">15~30 fps · frame_q (max=2)</text>
        </SubBox>

        <SubBox x={64} y={480} w={312} h={75}>
          <text x={64 + 12} y={480 + 24} className="lbl">② YOLO11l + ByteTrack</text>
          <text x={64 + 12} y={480 + 44} className="sm">person 트래킹 · 정규화 좌표</text>
          <text x={64 + 12} y={480 + 60} className="tt">GPU inference · annotated frame</text>
        </SubBox>

        <SubBox x={64} y={565} w={312} h={70}>
          <text x={64 + 12} y={565 + 24} className="lbl">③ ZoneMetrics (60s window)</text>
          <text x={64 + 12} y={565 + 44} className="sm">3 zones · entered/dwell/peak/engagement</text>
          <text x={64 + 12} y={565 + 60} className="tt">5s 주기 publish</text>
        </SubBox>

        <SubBox x={64} y={645} w={312} h={70}>
          <text x={64 + 12} y={645 + 24} className="lbl">④ RAM ring buffer (12s)</text>
          <text x={64 + 12} y={645 + 44} className="sm">ffmpeg fragmented mp4 chunks</text>
          <text x={64 + 12} y={645 + 60} className="tt">slice_window(t-5, t+5)</text>
        </SubBox>

        <SubBox x={64} y={725} w={312} h={60}>
          <text x={64 + 12} y={725 + 24} className="lbl">⑤ aiortc WebRTC MASTER</text>
          <text x={64 + 12} y={725 + 44} className="sm">{`<thing>-{street|booth}-signaling`}</text>
        </SubBox>

        {/* ────────── CLOUD 서비스 layer (좌) ────────── */}
        <IconBox x={440} y={110} w={300} h={80} stroke="b-cloud" icon="iot" title="IoT Core (MQTT)" sub="demo/{thing}/street/zone_metrics ·" sub2="result · narrative · cmd" delay={0.4} />
        <IconBox x={440} y={210} w={300} h={80} stroke="b-cloud" icon="kvs" title="Kinesis Video" sub="WebRTC signaling + 1h Stream" sub2="GetMedia → mp4 remux" delay={0.5} />
        <IconBox x={440} y={310} w={300} h={80} stroke="b-cloud" icon="lambda" title="Lambda Fleet (9)" sub="street-narrator · booth-wine-agent" sub2="zones-calibrator · admin" delay={0.6} />
        <IconBox x={440} y={410} w={300} h={80} stroke="b-cloud" icon="dynamodb" title="DynamoDB" sub="demo-events · demo-counts" sub2="demo-alerts · TTL 24h" delay={0.7} />
        <IconBox x={440} y={510} w={300} h={80} stroke="b-cloud" icon="s3" title="S3 (snapshots/{thing}/latest.jpg)" sub="raw frame 1장만 (admin Zones)" sub2="C-01: 영상 비저장" delay={0.8} />
        <IconBox x={440} y={610} w={300} h={80} stroke="b-cloud" icon="iam" title="IAM · TES Role Alias" sub="demo-nvr-tes-role" sub2="KVS · IoT · invoke 권한 부여" delay={0.9} />

        {/* ────────── CLOUD AI layer (우) ────────── */}
        <IconBox x={780} y={210} w={420} h={130} stroke="b-cloud-ai" icon="bedrock" title="Bedrock Claude Sonnet 4.6" sub="cross-region inference profile · tool-use" sub2="가설 → 근거 → 결론 narrative 생성" delay={1.1} bigIcon />
        <PegasusBox x={780} y={360} w={420} h={130} delay={1.2} />
        <ConsumerCallout x={780} y={510} w={420} h={180} delay={1.3} />

        {/* ────────── CONSUMERS ────────── */}
        <IconBox x={1240} y={110} w={420} h={120} stroke="b-out" icon="cloudfront" title="Dashboard (CloudFront SPA)" sub="React · KVS WebRTC · sonner toast" sub2="/live · /recorded · /booth · /admin" delay={1.7} />
        <IconBox x={1240} y={250} w={420} h={120} stroke="b-out" icon="sns" title="SNS Alert" sub="demo-staff-alert / -security-alert" sub2="/-safety-alert · 직원 모바일 알림" delay={1.8} />
        <BrowserBox x={1240} y={390} w={420} h={120} delay={1.9} />
        <OperatorBox x={1240} y={530} w={420} h={160} delay={2.0} />

        {/* ────────── 화살표 ────────── */}
        {/* Edge 내부 (수직) */}
        <AnimArrow d={`M${220},200 L${220},220`} cls="e-edge" delay={0.20} />
        <AnimArrow d={`M${220},310 L${220},340`} cls="e-edge" delay={0.30} />

        {/* Edge → Cloud */}
        <AnimArrow d={`M${390},435 C ${415},435 ${420},150 ${440},150`} cls="e-mqtt" delay={0.55} label="MQTT publish" labelXY={[400, 160]} />
        <AnimArrow d={`M${390},755 C ${415},755 ${420},250 ${440},250`} cls="e-edge" delay={0.65} label="WebRTC peer" labelXY={[400, 295]} />
        <AnimArrow d={`M${390},680 C ${415},680 ${420},350 ${440},350`} cls="e-edge" delay={0.70} label="Direct Invoke" labelXY={[400, 365]} />

        {/* Cloud 내부 — Lambda → AI/저장 */}
        <AnimArrow d={`M${740},350 C ${760},350 ${770},275 ${780},275`} cls="e-cloud" delay={1.10} />
        <AnimArrow d={`M${740},350 C ${760},350 ${770},425 ${780},425`} cls="e-cloud" delay={1.15} />
        <AnimArrow d={`M${740},250 C ${760},250 ${770},275 ${780},275`} cls="e-cloud" delay={1.05} />

        {/* Cloud → Consumers */}
        <AnimArrow d={`M${740},150 C ${980},150 ${1100},170 ${1240},170`} cls="e-out" delay={1.7} />
        <AnimArrow d={`M${740},250 C ${980},250 ${1100},450 ${1240},450`} cls="e-out" delay={1.75} />
        <AnimArrow d={`M${740},350 C ${980},350 ${1100},310 ${1240},310`} cls="e-out" delay={1.80} />

        {/* Consumers 내부 */}
        <AnimArrow d={`M${1450},370 L${1450},390`} cls="e-out" delay={1.95} />
        <AnimArrow d={`M${1450},510 L${1450},530`} cls="e-out" delay={2.05} />
        <AnimArrow d={`M${1450},230 C ${1500},230 ${1500},560 ${1450},580`} cls="e-out" delay={2.10} />

        {/* 펄스 도트 — 데이터 흐름 강조 (몇 개만) */}
        <PulseDot path={[[390, 435], [440, 150]]} color="#F472B6" delay={1.4} />
        <PulseDot path={[[390, 755], [440, 250]]} color="#22D3EE" delay={1.6} />
        <PulseDot path={[[740, 350], [780, 275]]} color="#A78BFA" delay={1.8} />
        <PulseDot path={[[740, 250], [1240, 170]]} color="#34D399" delay={2.2} />

        {/* 하단 캡션 — SVG 안에서 그려서 안 어긋남 */}
        <CaptionRow y={840} />
      </svg>
    </div>
  );
}

function Box({
  x, y, w, h, stroke, delay = 0, children,
}: {
  x: number; y: number; w: number; h: number;
  stroke: string; delay?: number;
  children?: React.ReactNode;
}) {
  return (
    <motion.g
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ delay, duration: 0.45 }}
    >
      <rect x={x} y={y} width={w} height={h} rx="10" className={`b ${stroke}`} />
      {children}
    </motion.g>
  );
}

function NodeText({ x, y, title, sub }: { x: number; y: number; title: string; sub: string }) {
  return (
    <>
      <text x={x} y={y} className="lbl-bd">{title}</text>
      <text x={x} y={y + 22} className="sm">{sub}</text>
    </>
  );
}

function SubBox({ x, y, w, h, children }: {
  x: number; y: number; w: number; h: number; children?: React.ReactNode;
}) {
  return (
    <>
      <rect x={x} y={y} width={w} height={h} rx="6" fill="#0B1224" stroke="#1E293B" strokeWidth="1" />
      {children}
    </>
  );
}

function IconBox({
  x, y, w, h, stroke, icon, title, sub, sub2, delay = 0, bigIcon = false,
}: {
  x: number; y: number; w: number; h: number;
  stroke: string; icon: string; title: string;
  sub: string; sub2?: string;
  delay?: number; bigIcon?: boolean;
}) {
  const iconSize = bigIcon ? 64 : 48;
  const ix = x + 18;
  const iy = y + (h - iconSize) / 2;
  const tx = ix + iconSize + 14;
  return (
    <motion.g
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay, duration: 0.45 }}
    >
      <rect x={x} y={y} width={w} height={h} rx="10" className={`b ${stroke}`} />
      <image href={ICON(icon)} x={ix} y={iy} width={iconSize} height={iconSize} />
      <text x={tx} y={y + (sub2 ? 32 : 38)} className="lbl-bd">{title}</text>
      <text x={tx} y={y + (sub2 ? 52 : 60)} className="sm">{sub}</text>
      {sub2 && <text x={tx} y={y + 70} className="sm">{sub2}</text>}
    </motion.g>
  );
}

function PegasusBox({ x, y, w, h, delay }: { x: number; y: number; w: number; h: number; delay: number }) {
  const ix = x + 18;
  const iy = y + (h - 64) / 2;
  return (
    <motion.g
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay, duration: 0.45 }}
    >
      <rect x={x} y={y} width={w} height={h} rx="10" className="b" stroke="#E879F988" />
      <defs>
        <linearGradient id="pegasusGrad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#7C2D6F" />
          <stop offset="50%" stopColor="#E11D74" />
          <stop offset="100%" stopColor="#FF6B7D" />
        </linearGradient>
      </defs>
      <rect x={ix} y={iy} width={64} height={64} rx="8" fill="url(#pegasusGrad)" />
      <text x={ix + 32} y={iy + 40} className="lbl-bd" textAnchor="middle" fill="white" fontWeight="700" fontSize="18">P12</text>
      <text x={ix + 64 + 14} y={y + 32} className="lbl-bd">Pegasus 1.2 (TwelveLabs VLM)</text>
      <text x={ix + 64 + 14} y={y + 52} className="sm">영상 클립을 자연어로 이해 (장면·맥락)</text>
      <text x={ix + 64 + 14} y={y + 70} className="sm">C-02 외부 예외 1개 — 핵심 차별화 포인트</text>
    </motion.g>
  );
}

function ConsumerCallout({ x, y, w, h, delay }: { x: number; y: number; w: number; h: number; delay: number }) {
  return (
    <motion.g
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ delay, duration: 0.5 }}
    >
      <rect x={x} y={y} width={w} height={h} rx="10" fill="#3B0F6B22" stroke="#A78BFA66" strokeWidth="1.5" />
      <text x={x + 18} y={y + 30} className="lbl-bd" fill="#C4B5FD">VLM × LLM 조합의 힘</text>
      <text x={x + 18} y={y + 56} className="sm" fill="#E2E8F0">▸ Pegasus가 영상 클립의 맥락을 자연어로 출력</text>
      <text x={x + 18} y={y + 76} className="sm" fill="#E2E8F0">▸ Claude 4.6이 그 맥락 + 메트릭으로 의사결정</text>
      <text x={x + 18} y={y + 96} className="sm" fill="#E2E8F0">▸ "왜 응대해야 하는지"까지 자연어 narrative 생성</text>
      <text x={x + 18} y={y + 124} className="tt">기존 ML: bbox 좌표 + 카운트만 → 운영자가 직접 영상을 다시 봐야 했음</text>
      <text x={x + 18} y={y + 144} className="tt">VLM/LLM 조합: 장면 이해 + 자연어 가이드 → 즉시 행동 가능한 인사이트</text>
    </motion.g>
  );
}

function BrowserBox({ x, y, w, h, delay }: { x: number; y: number; w: number; h: number; delay: number }) {
  return (
    <motion.g
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ delay, duration: 0.45 }}
    >
      <rect x={x} y={y} width={w} height={h} rx="10" className="b b-out" />
      <rect x={x + 18} y={y + (h - 48) / 2} width={48} height={48} rx="6" fill="#1E40AF" />
      <rect x={x + 22} y={y + (h - 48) / 2 + 4} width={40} height={28} rx="2" fill="white" />
      <text x={x + 80} y={y + 36} className="lbl-bd">실시간 인사이트</text>
      <text x={x + 80} y={y + 56} className="sm">통행 → 인식 → 접근 → 응대 funnel</text>
      <text x={x + 80} y={y + 74} className="sm">narrative 스트리밍 + booth 글로벌 모달</text>
      <text x={x + 80} y={y + 92} className="tt">실시간 업데이트 5s · narrative 15s · clip on demand</text>
    </motion.g>
  );
}

function OperatorBox({ x, y, w, h, delay }: { x: number; y: number; w: number; h: number; delay: number }) {
  return (
    <motion.g
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ delay, duration: 0.45 }}
    >
      <rect x={x} y={y} width={w} height={h} rx="10" className="b b-out" />
      <g transform={`translate(${x + 22},${y + 38})`}>
        <circle cx="14" cy="14" r="10" fill="#34D399" />
        <path d="M14 26 L14 50 M14 32 L4 44 M14 32 L24 44 M14 50 L6 70 M14 50 L22 70" stroke="#34D399" strokeWidth="3" strokeLinecap="round" fill="none" />
      </g>
      <text x={x + 80} y={y + 38} className="lbl-bd">현장 운영자 / 직원 / 보안</text>
      <text x={x + 80} y={y + 60} className="sm">▸ 모바일 SNS 알림 — 즉시 응대</text>
      <text x={x + 80} y={y + 80} className="sm">▸ 대시보드 BoothEventModal — 응대 가이드 카드</text>
      <text x={x + 80} y={y + 100} className="sm">▸ 보안 알림 — 자연어 상황 요약</text>
      <text x={x + 80} y={y + 130} className="tt">기존 NVR: 영상 다시보기 / 알람 음성 / 룰베이스 토스트</text>
      <text x={x + 80} y={y + 146} className="tt">VLM 시스템: "왜 알림이 왔는지" + "어떻게 행동할지"</text>
    </motion.g>
  );
}

function AnimArrow({
  d, cls, delay, label, labelXY,
}: {
  d: string; cls: string; delay: number; label?: string; labelXY?: [number, number];
}) {
  return (
    <g>
      <motion.path
        d={d}
        className={cls}
        initial={{ pathLength: 0, opacity: 0 }}
        animate={{ pathLength: 1, opacity: 1 }}
        transition={{ duration: 0.6, delay }}
      />
      {label && labelXY && (
        <motion.text
          x={labelXY[0]}
          y={labelXY[1]}
          className="tt"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: delay + 0.3 }}
        >
          {label}
        </motion.text>
      )}
    </g>
  );
}

function PulseDot({ path, color, delay }: { path: [[number, number], [number, number]]; color: string; delay: number }) {
  const [[x1, y1], [x2, y2]] = path;
  return (
    <motion.circle
      r="4"
      fill={color}
      initial={{ cx: x1, cy: y1, opacity: 0 }}
      animate={{
        cx: [x1, x2],
        cy: [y1, y2],
        opacity: [0, 1, 1, 0],
      }}
      transition={{
        duration: 1.6,
        delay,
        repeat: Infinity,
        repeatDelay: 2.4,
        times: [0, 0.1, 0.85, 1],
      }}
    />
  );
}

function CaptionRow({ y }: { y: number }) {
  const items: Array<{ x: number; w: number; tone: string; bg: string; stroke: string; text: string }> = [
    { x: 20,   w: 380, tone: "#67E8F9", bg: "#22D3EE15", stroke: "#22D3EE55", text: "영상은 Edge에서만 처리. C-01 Zero Persistence" },
    { x: 420,  w: 780, tone: "#C4B5FD", bg: "#A78BFA15", stroke: "#A78BFA55", text: "메트릭 + 클립만 Cloud로 흘러 Bedrock + Pegasus가 분석" },
    { x: 1220, w: 460, tone: "#6EE7B7", bg: "#34D39915", stroke: "#34D39955", text: "결과는 실시간 대시보드 + SNS 알림으로 현장에 전달" },
  ];
  return (
    <g>
      {items.map((it, i) => (
        <g key={i}>
          <rect x={it.x} y={y} width={it.w} height={28} rx="6" fill={it.bg} stroke={it.stroke} strokeWidth="1" />
          <text x={it.x + 14} y={y + 19} className="sm" fill={it.tone}>{it.text}</text>
        </g>
      ))}
    </g>
  );
}
