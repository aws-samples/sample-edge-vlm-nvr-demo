const TOPICS = {
  allAlerts: "demo/alert/+",
  allNvrEvents: "demo/nvr/+/event",
  allNvrResults: "demo/nvr/+/result",
  allNvrStatus: "demo/nvr/+/status",
  // RTSP hot-reload status emitted by com.demo.kvs.producer (Live + Recorded
  // NVRs). Payload: { camera, status: "applying"|"error", applied_at, error? }.
  allNvrRtspStatus: "demo/nvr/+/status/rtsp",
  dashboardUpdate: "demo/dashboard/update",
  boothGuideCard: "demo/booth/guide_card",
  boothAgentTimeline: "demo/booth/agent_timeline",
  boothStaffNotification: "demo/booth/staff_notification",
} as const;

export const TRAFFIC_ANALYSIS_TOPIC_FILTER = "demo/nvr/+/traffic_analysis";

// ── wine.select topics ──────────────────────────────────────
// One filter set covers both live and test envs via the `+` wildcard.
// MqttProvider applies env matching via routeWineTopic.
export const WINE_TOPIC_FILTERS = {
  detect:    "demo/wine/+/event",
  heartbeat: "demo/wine/+/heartbeat",
  cycleEnd:  "demo/wine/+/cycle_end",
  // bbox overlay stream — wine.select 1.1.6+ publishes per-inference
  // detections at capture_fps (~2 Hz).
  detection: "demo/wine/+/detection",
  // trigger is publish-only from the dashboard, but we still subscribe so a
  // multi-tab session sees its own publishes echoed (helps QA).
  trigger:   "demo/wine/+/trigger",
} as const;

export const WINE_SUBSCRIBE_TOPICS: readonly string[] = [
  WINE_TOPIC_FILTERS.detect,
  WINE_TOPIC_FILTERS.heartbeat,
  WINE_TOPIC_FILTERS.cycleEnd,
  WINE_TOPIC_FILTERS.detection,
  // intentionally omit `trigger` from auto-subscribe (publish-only).
];

// Edge-redesign Phase B+ topic schema: edge components publish under
// `demo/<thing>/<role>/<kind>` (e.g. `demo/nvr-live/booth/event`,
// `demo/nvr-recorded/street/result`). The `<thing>` and `<role>` slots
// both use `+` wildcards here so the dashboard can subscribe once and
// route messages by parsing the topic in MqttProvider.
export const THING_BOOTH_FILTERS = {
  event:        "demo/+/booth/event",
  trigger:      "demo/+/booth/trigger",
  heartbeat:    "demo/+/booth/heartbeat",
  cycleEnd:     "demo/+/booth/cycle_end",
  detection:    "demo/+/booth/detection",
  guideCard:    "demo/+/booth/guide_card",
  agentTimeline: "demo/+/booth/agent_timeline",
  staffNotif:   "demo/+/booth/staff_notification",
} as const;

export const THING_STREET_FILTERS = {
  result:       "demo/+/street/result",
  event:        "demo/+/street/event",
  detection:    "demo/+/street/detection",
  // demo-street-narrator publishes Pegasus narrative bullets here after the
  // edge component invokes it (1.0.8 periodic + rule-based triggers).
  narrative:    "demo/+/street/narrative",
  zoneMetrics:  "demo/+/street/zone_metrics",
} as const;

export const THING_SUBSCRIBE_TOPICS: readonly string[] = [
  ...Object.values(THING_BOOTH_FILTERS),
  ...Object.values(THING_STREET_FILTERS),
];

export const SUBSCRIBE_TOPICS: readonly string[] = [
  TOPICS.allAlerts,
  TOPICS.allNvrEvents,
  TOPICS.allNvrResults,
  TOPICS.allNvrStatus,
  TOPICS.allNvrRtspStatus,
  TOPICS.dashboardUpdate,
  TOPICS.boothGuideCard,
  TOPICS.boothAgentTimeline,
  TOPICS.boothStaffNotification,
  TRAFFIC_ANALYSIS_TOPIC_FILTER,
  ...WINE_SUBSCRIBE_TOPICS,
  ...THING_SUBSCRIBE_TOPICS,
];

// Parse `demo/<thing>/<role>/<kind>` — returns null if the topic is not
// one of the new thing-scoped variants.
export function parseThingRoleTopic(
  topic: string,
): { thing: string; role: "booth" | "street"; kind: string } | null {
  const parts = topic.split("/");
  if (parts.length !== 4 || parts[0] !== "demo") return null;
  const role = parts[2];
  if (role !== "booth" && role !== "street") return null;
  return { thing: parts[1], role, kind: parts[3] };
}

export function parseNvrCameraId(topic: string): string | null {
  // demo/nvr/{camera_id}/event
  const parts = topic.split("/");
  if (parts.length >= 4 && parts[0] === "demo" && parts[1] === "nvr") {
    return parts[2];
  }
  return null;
}

// demo/nvr/{camera_id}/traffic_analysis → camera_id (else null)
export function parseTrafficAnalysisCameraId(topic: string): string | null {
  const parts = topic.split("/");
  if (
    parts.length === 4 &&
    parts[0] === "demo" &&
    parts[1] === "nvr" &&
    parts[3] === "traffic_analysis"
  ) {
    return parts[2];
  }
  return null;
}

// demo/nvr/{device_id}/status → device_id 반환, 아니면 null
export function parseNvrStatusTopic(topic: string): string | null {
  const parts = topic.split("/");
  if (
    parts.length === 4 &&
    parts[0] === "demo" &&
    parts[1] === "nvr" &&
    parts[3] === "status"
  ) {
    return parts[2];
  }
  return null;
}

// demo/nvr/{device_id}/status/rtsp → device_id 반환, 아니면 null.
// com.demo.kvs.producer publishes { camera, status: "applying"|"error",
// applied_at, error? } on this topic when an updateRtsp() request is received.
export function parseNvrRtspStatusTopic(topic: string): string | null {
  const parts = topic.split("/");
  if (
    parts.length === 5 &&
    parts[0] === "demo" &&
    parts[1] === "nvr" &&
    parts[3] === "status" &&
    parts[4] === "rtsp"
  ) {
    return parts[2];
  }
  return null;
}

export function parseAlertType(topic: string): string | null {
  // demo/alert/{alert_type}
  const parts = topic.split("/");
  if (parts.length === 3 && parts[0] === "demo" && parts[1] === "alert") {
    return parts[2];
  }
  return null;
}

// ── VLM compare (/test/street/vlm) ─────────────────────────────────────
// Topics published by the 3 SmolVLM2 EC2 (spec §5 of
// 2026-05-06-vlm-compare-3way-design.md).
export const VLM_RESULT_TOPIC_FILTER = "demo/test/street/vlm/+/result";
export const VLM_STAT_TOPIC_FILTER = "demo/test/street/vlm/+/stat";

export const VLM_COMPARE_SUBSCRIBE_TOPICS: readonly string[] = [
  VLM_RESULT_TOPIC_FILTER,
  VLM_STAT_TOPIC_FILTER,
];

export type VlmTopicKind = "result" | "stat";

export function parseVlmModelId(topic: string): string | null {
  // demo/test/street/vlm/{model_id}/{result|stat}
  const parts = topic.split("/");
  if (parts.length !== 6) return null;
  if (
    parts[0] !== "demo" || parts[1] !== "test" ||
    parts[2] !== "street" || parts[3] !== "vlm"
  ) return null;
  return parts[4] || null;
}

export function parseVlmTopicKind(topic: string): VlmTopicKind | null {
  const parts = topic.split("/");
  if (parts.length !== 6) return null;
  if (parts[5] === "result") return "result";
  if (parts[5] === "stat") return "stat";
  return null;
}
