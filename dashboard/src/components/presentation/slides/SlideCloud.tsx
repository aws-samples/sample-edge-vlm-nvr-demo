import { motion } from "framer-motion";
import { Glyph } from "../awsGlyphs";

const LAMBDAS = [
  { name: "demo-street-narrator", role: "거리 narrative — Pegasus + Claude" },
  { name: "demo-booth-wine-agent", role: "와인 응대 판단 — VLM + tool use" },
  { name: "demo-zones-calibrator", role: "Bedrock vision으로 zone 추천" },
  { name: "demo-alert-handler", role: "MQTT → SNS 라우팅" },
  { name: "demo-rest-api", role: "대시보드 REST endpoint" },
];

const STACKS = [
  "DemoNvr",
  "DemoFunctions",
  "DemoDashboard",
  "DemoNvrLive",
  "DemoNvrRecorded",
  "DemoBooth",
  "DemoAdmin",
  "DemoIot",
  "DemoKvs",
  "DemoStorage",
  "DemoNetwork",
];

const SERVICES: Array<{
  kind: Parameters<typeof Glyph>[0]["kind"];
  label: string;
  sub: string;
}> = [
  { kind: "lambda", label: "Lambda", sub: "9 함수" },
  { kind: "iot", label: "IoT Core", sub: "MQTT" },
  { kind: "kvs", label: "KVS", sub: "WebRTC + Stream" },
  { kind: "bedrock", label: "Bedrock", sub: "Claude 4.6" },
  { kind: "s3", label: "S3", sub: "snapshot · artifact" },
  { kind: "dynamodb", label: "DynamoDB", sub: "events · counts" },
  { kind: "sns", label: "SNS", sub: "staff · security" },
  { kind: "iam", label: "IAM", sub: "TES Role" },
  { kind: "cloudwatch", label: "CloudWatch", sub: "Logs · Alarms" },
  { kind: "apigw", label: "API Gateway", sub: "REST" },
  { kind: "cloudfront", label: "CloudFront", sub: "Dashboard CDN" },
  { kind: "greengrass", label: "Greengrass", sub: "3 components" },
];

export function SlideCloudBody() {
  return (
    <div className="h-full grid grid-cols-[1.05fr_1fr] gap-5">
      <div className="rounded-xl border border-slate-700/60 bg-slate-900/40 p-5 flex flex-col gap-4">
        <Header
          tone="cyan"
          eyebrow="CDK Python · ap-northeast-2"
          title="스택 13개 + AWS 서비스 12종"
        />

        <div>
          <div className="font-display text-[10px] uppercase tracking-widest text-slate-400 mb-2">
            CDK Stacks
          </div>
          <div className="grid grid-cols-3 gap-1.5">
            {STACKS.map((s, i) => (
              <motion.div
                key={s}
                initial={{ opacity: 0, x: -6 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: 0.04 * i }}
                className="rounded border border-slate-700/60 bg-slate-950/40 px-2 py-1.5 font-mono text-[10.5px] text-slate-200 truncate"
              >
                {s}
              </motion.div>
            ))}
          </div>
        </div>

        <div>
          <div className="font-display text-[10px] uppercase tracking-widest text-slate-400 mb-2">
            AWS Services
          </div>
          <div className="grid grid-cols-4 gap-2">
            {SERVICES.map((sv, i) => (
              <motion.div
                key={sv.kind}
                initial={{ opacity: 0, scale: 0.95 }}
                animate={{ opacity: 1, scale: 1 }}
                transition={{ delay: 0.04 * i }}
                className="flex flex-col items-center gap-1 rounded-md border border-slate-700/60 bg-slate-950/40 px-2 py-2.5"
              >
                <Glyph kind={sv.kind} size={36} />
                <div className="font-display text-[11px] text-slate-100 leading-tight text-center">
                  {sv.label}
                </div>
                <div className="font-mono text-[9px] text-slate-400 text-center leading-tight">
                  {sv.sub}
                </div>
              </motion.div>
            ))}
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-slate-700/60 bg-slate-900/40 p-5 flex flex-col gap-4">
        <Header tone="violet" eyebrow="Lambda fleet" title="핵심 함수 5개 (총 9개)" />

        <div className="space-y-2">
          {LAMBDAS.map((l, i) => (
            <motion.div
              key={l.name}
              initial={{ opacity: 0, x: 6 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ delay: 0.06 * i }}
              className="flex items-center gap-3 rounded border border-slate-700/60 bg-slate-950/40 px-3 py-2.5"
            >
              <Glyph kind="lambda" size={32} />
              <div className="min-w-0 flex-1">
                <div className="font-mono text-[12px] text-slate-100 truncate">
                  {l.name}
                </div>
                <div className="text-[11px] text-slate-400 leading-tight mt-0.5">
                  {l.role}
                </div>
              </div>
            </motion.div>
          ))}
        </div>

        <div className="mt-auto rounded-md border border-violet-400/30 bg-violet-500/10 px-3 py-2 text-[11px] text-violet-100 font-mono leading-relaxed">
          street-narrator / booth-wine-agent는 Edge에서 함수 ARN으로 직접 호출.
          API Gateway는 dashboard REST + admin/cameras에만 사용.
        </div>
      </div>
    </div>
  );
}

function Header({ tone, eyebrow, title }: { tone: "cyan" | "violet"; eyebrow: string; title: string }) {
  const text = { cyan: "text-cyan-300", violet: "text-violet-300" }[tone];
  return (
    <div>
      <div className={`font-display text-[10px] uppercase tracking-widest ${text}`}>
        {eyebrow}
      </div>
      <div className="font-display text-xl text-white">{title}</div>
    </div>
  );
}
