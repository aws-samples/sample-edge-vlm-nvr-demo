import { SlideShell, type Slide } from "../components/presentation/SlideShell";
import { SlideTitleBody } from "../components/presentation/slides/SlideTitle";
import { SlideWhyVlmBody } from "../components/presentation/slides/SlideWhyVlm";
import { SlideArchitectureBigBody } from "../components/presentation/slides/SlideArchitectureBig";
import { SlideScenariosBody } from "../components/presentation/slides/SlideScenarios";
import { SlideEdgeStackBody } from "../components/presentation/slides/SlideEdgeStack";
import { SlideZonesBody } from "../components/presentation/slides/SlideZones";
import { SlideDataFlowBody } from "../components/presentation/slides/SlideDataFlow";
import { SlideAiBody } from "../components/presentation/slides/SlideAi";
import { SlideKvsBody } from "../components/presentation/slides/SlideKvs";
import { SlideBoothCycleBody } from "../components/presentation/slides/SlideBoothCycle";
import { SlideCloudBody } from "../components/presentation/slides/SlideCloud";
import { SlideConstraintsBody } from "../components/presentation/slides/SlideConstraints";
import { SlideOutroBody } from "../components/presentation/slides/SlideOutro";

const SLIDES: Slide[] = [
  {
    id: "title",
    title: "AWS Summit Seoul 2026 · Vision Demo",
    subtitle: "Hybrid Edge-Cloud Realtime Vision",
    badge: "01 · 표지",
    body: <SlideTitleBody />,
  },
  {
    id: "why-vlm",
    title: "왜 VLM인가? — bbox에서 맥락으로",
    subtitle: "기존 NVR + 전통 ML vs. Cloud + VLM",
    badge: "02 · WHY",
    body: <SlideWhyVlmBody />,
  },
  {
    id: "architecture-big",
    title: "전체 아키텍처 한 화면",
    subtitle: "Camera · NVR · KVS/IoT · Lambda · Bedrock + Pegasus · Dashboard · SNS",
    badge: "03 · 전체 아키텍처",
    body: <SlideArchitectureBigBody />,
  },
  {
    id: "scenarios",
    title: "4개 데모 시나리오",
    subtitle: "Live A · Live B · Live C · Pre-recorded",
    badge: "04 · 시나리오",
    body: <SlideScenariosBody />,
  },
  {
    id: "edge",
    title: "Edge / Greengrass 컴포넌트",
    subtitle: "street.analyze · wine.select · kvs.producer 1.0.0",
    badge: "05 · Edge 스택",
    body: <SlideEdgeStackBody />,
  },
  {
    id: "zones",
    title: "ZoneMetrics 알고리즘",
    subtitle: "3 zones · 60s rolling window · point_in_polygon",
    badge: "06 · Zone 모델",
    body: <SlideZonesBody />,
  },
  {
    id: "data-flow",
    title: "데이터 흐름 (FR-01)",
    subtitle: "Frame · Metric · Narrative — 세 갈래 파이프라인",
    badge: "07 · 데이터 흐름",
    body: <SlideDataFlowBody />,
  },
  {
    id: "ai",
    title: "AI 파이프라인",
    subtitle: "Pegasus 1.2 (VLM) + Bedrock Claude 4.6 (LLM)",
    badge: "08 · AI",
    body: <SlideAiBody />,
  },
  {
    id: "kvs",
    title: "KVS · WebRTC 토폴로지",
    subtitle: "WebRTC 시그널링 채널 + 1시간 보존 스트림",
    badge: "09 · KVS",
    body: <SlideKvsBody />,
  },
  {
    id: "cloud",
    title: "Cloud · CDK 스택과 Lambda",
    subtitle: "13 stacks · 10 functions · Python CDK v2",
    badge: "10 · Cloud",
    body: <SlideCloudBody />,
  },
  {
    id: "booth-cycle",
    title: "부스 응대 사이클 머신",
    subtitle: "useBoothToastStore · sonner + global modal",
    badge: "11 · 사이클 머신",
    body: <SlideBoothCycleBody />,
  },
  {
    id: "constraints",
    title: "핵심 제약 C-01 ~ C-04",
    subtitle: "Zero Persistence · AWS-First · Offline · Stability",
    badge: "12 · 제약",
    body: <SlideConstraintsBody />,
  },
  {
    id: "outro",
    title: "마무리 + 참고 링크",
    subtitle: "코드 · 문서 · QR",
    badge: "13 · 마무리",
    body: <SlideOutroBody />,
  },
];

export function ReferencePage() {
  return <SlideShell slides={SLIDES} />;
}
