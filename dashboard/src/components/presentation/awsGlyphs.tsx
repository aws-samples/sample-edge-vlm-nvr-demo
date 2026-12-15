// AWS 공식 Architecture Icons (Q2 2026, Asset Package 04302026)에서 추출한
// 64px 서비스 아이콘을 dashboard/public/aws-icons/ 아래에 두고 <img>로 직접
// 사용합니다. 라이선스: AWS Architecture Icons Terms (presentations/architecture
// 다이어그램 자유 사용 허용).
import { type ReactNode } from "react";

const AWS_ICON_PATHS = {
  lambda: "/aws-icons/lambda.svg",
  iot: "/aws-icons/iot-core.svg",
  greengrass: "/aws-icons/greengrass.svg",
  kvs: "/aws-icons/kvs.svg",
  bedrock: "/aws-icons/bedrock.svg",
  s3: "/aws-icons/s3.svg",
  dynamodb: "/aws-icons/dynamodb.svg",
  sns: "/aws-icons/sns.svg",
  cloudwatch: "/aws-icons/cloudwatch.svg",
  iam: "/aws-icons/iam.svg",
  apigw: "/aws-icons/apigw.svg",
  cloudfront: "/aws-icons/cloudfront.svg",
} as const;

type AwsKind = keyof typeof AWS_ICON_PATHS;
type Props = { size?: number; label?: string };

export function Glyph({ kind, size = 40 }: Props & { kind: AwsKind }) {
  return (
    <img
      src={AWS_ICON_PATHS[kind]}
      width={size}
      height={size}
      alt={kind}
      draggable={false}
      className="select-none"
      style={{ width: size, height: size }}
    />
  );
}

// ── 외부 / 비-AWS 글리프 (Pegasus, NVR, Camera, ML/VLM) ─────────────────
// 같은 룩 (rounded square + 그라데이션 + 흰 심볼)으로 통일.
const Wrap = ({
  size,
  bg,
  children,
}: {
  size: number;
  bg: string;
  children: ReactNode;
}) => (
  <div
    className="rounded-md flex items-center justify-center shrink-0"
    style={{
      width: size,
      height: size,
      background: bg,
    }}
  >
    {children}
  </div>
);

export function GlyphPegasus({ size = 40 }: Props) {
  return (
    <Wrap size={size} bg="linear-gradient(135deg,#7C2D6F 0%,#E11D74 50%,#FF6B7D 100%)">
      <span
        className="font-display text-white font-bold tracking-tight"
        style={{ fontSize: size * 0.34 }}
      >
        P12
      </span>
    </Wrap>
  );
}

export function GlyphCamera({ size = 40 }: Props) {
  return (
    <Wrap size={size} bg="linear-gradient(135deg,#0F172A 0%,#1E293B 100%)">
      <svg width={size * 0.7} height={size * 0.55} viewBox="0 0 32 24">
        <rect x="2" y="3" width="20" height="18" rx="1.5" fill="white" />
        <path d="M22 8 L30 3 V21 L22 16 Z" fill="white" />
        <circle cx="12" cy="12" r="5" fill="#22D3EE" />
        <circle cx="12" cy="12" r="2" fill="#0F172A" />
      </svg>
    </Wrap>
  );
}

export function GlyphMlBox({ size = 40 }: Props) {
  return (
    <Wrap size={size} bg="linear-gradient(135deg,#475569 0%,#64748B 100%)">
      <svg width={size * 0.62} height={size * 0.62} viewBox="0 0 24 24">
        <rect x="3" y="3" width="18" height="18" rx="1" fill="none" stroke="white" strokeWidth="1.5" />
        <rect x="6" y="9" width="6" height="5" fill="none" stroke="#22D3EE" strokeWidth="1.5" />
        <rect x="13" y="11" width="5" height="4" fill="none" stroke="#22D3EE" strokeWidth="1.5" />
        <text x="6" y="8" fontSize="3" fill="white" fontFamily="ui-monospace,monospace">person</text>
      </svg>
    </Wrap>
  );
}

export function GlyphVlmBrain({ size = 40 }: Props) {
  return (
    <Wrap size={size} bg="linear-gradient(135deg,#3B0F6B 0%,#7C3AED 50%,#E11D74 100%)">
      <svg width={size * 0.62} height={size * 0.62} viewBox="0 0 24 24">
        <path
          d="M8 4 C5 4 3 7 3 10 C3 12 4 13 4 14 C4 16 5 18 7 18 L7 20 H10 L10 18 L14 18 L14 20 H17 L17 18 C19 18 20 16 20 14 C20 13 21 12 21 10 C21 7 19 4 16 4 C14 4 13 5 12 6 C11 5 10 4 8 4 Z"
          fill="white"
        />
        <circle cx="9" cy="11" r="1" fill="#3B0F6B" />
        <circle cx="14" cy="11" r="1" fill="#3B0F6B" />
        <path d="M9 14 Q12 16 15 14" stroke="#3B0F6B" strokeWidth="1.2" fill="none" />
      </svg>
    </Wrap>
  );
}
