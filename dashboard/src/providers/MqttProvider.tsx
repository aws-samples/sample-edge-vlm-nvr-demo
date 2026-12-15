import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import { env, assertLiveConfig } from "../env";
import type { MqttClientLike } from "../mqtt/client";
import { createMockMqttClient } from "../mqtt/mockClient";
import {
  SUBSCRIBE_TOPICS,
  VLM_COMPARE_SUBSCRIBE_TOPICS,
  parseAlertType,
  parseNvrCameraId,
  parseNvrRtspStatusTopic,
  parseNvrStatusTopic,
  parseThingRoleTopic,
  parseVlmModelId,
  parseVlmTopicKind,
} from "../mqtt/topics";
import { useMqttStore } from "../store/useMqttStore";
import { useMqttClient } from "../store/useMqttClient";
import { useStreetAnalyticsStore } from "../store/useStreetAnalyticsStore";
import { useStreetEventsStore } from "../store/useStreetEventsStore";
import { useBoothInsightStore } from "../store/useBoothInsightStore";
import { useZoneMetricsStore, type ZoneMetricsSnapshot } from "../store/useZoneMetricsStore";
import { useBoothStore } from "../store/useBoothStore";
import { useBoothToastStore } from "../store/useBoothToastStore";
import { useNvrStatusStore } from "../store/useNvrStatusStore";
import { useRtspStatusStore } from "../store/useRtspStatusStore";
import type { NvrStatus } from "../types/nvrStatus";
import {
  useVlmCompareStore,
  adaptVlmResultPayload,
  adaptVlmStatPayload,
  adaptYoloResultPayload,
  type VlmModelId,
  VLM_MODEL_IDS,
} from "../store/useVlmCompareStore";
import type {
  AgentTimelinePayload,
  GuideCardPayload,
  StaffNotification,
  WineDetectEvent,
  WineDetectionFrame,
  WineHeartbeat,
  WineCycleEnd,
} from "../types/booth";
import {
  VEHICLE_CLASSES,
  type Alert,
  type EventType,
  type NvrEvent,
  type VehicleClass,
} from "../types/events";
import { useActiveContextStore } from "../store/useActiveContextStore";

/**
 * Check if an MQTT topic matches the active page context (thing, role).
 *
 * Topics under demo/<thing>/<role>/... are context-scoped. Returns true only
 * when the active context's thing and role match the topic's segments.
 *
 * Global topics (demo/dashboard/..., demo/alert/...) should NOT pass through
 * this filter — they broadcast to all pages regardless of active context.
 */
export function matchesActiveContext(
  topic: string,
  ctx: { thing: string | null; role: "street" | "booth" | null },
): boolean {
  if (!ctx.thing || !ctx.role) return false;
  const parts = topic.split("/");
  if (parts.length < 4 || parts[0] !== "demo") return false;
  return parts[1] === ctx.thing && parts[2] === ctx.role;
}

/**
 * Check if a legacy camera ID matches the active context.
 * Legacy camera IDs like "demo-street-recorded" map to:
 *   - thing: "nvr-recorded" (env: recorded)
 *   - role: "street"
 */
function matchesLegacyCameraContext(
  cameraId: string,
  ctx: { thing: string | null; role: "street" | "booth" | null },
): boolean {
  if (!ctx.thing || !ctx.role) return false;

  // Parse camera ID: demo-<role>-<env>
  const match = cameraId.match(/^demo-(street|booth)-(live|recorded)$/);
  if (!match) return false;

  const role = match[1] as "street" | "booth";
  const env = match[2] as "live" | "recorded";
  const thing = `nvr-${env}`;

  return thing === ctx.thing && role === ctx.role;
}

/**
 * Route a wine.select topic into the booth store.
 *
 * Returns:
 *   - true  : topic matched the wine namespace (handler should stop here)
 *   - false : topic is not a wine topic (caller continues to other branches)
 *
 * env mismatch: returns true (claimed) but performs no state change — drops
 * silently so a dashboard pinned to "recorded" env never reacts to "live" events.
 */
export function routeWineTopic(topic: string, payload: unknown): boolean {
  const m = topic.match(/^demo\/wine\/booth-bar-(live|recorded)\/(event|heartbeat|cycle_end|trigger|detection)$/);
  if (!m) return false;
  const topicEnv = m[1] as "live" | "recorded";
  const kind = m[2];
  // NOTE: booth toasts are global — do NOT gate on the legacy
  // useBoothStore.boothEnv (only set when a BoothPage is mounted). Both
  // live and recorded wine cycles flow into useBoothToastStore so a toast
  // can appear from any route (Street / Admin / etc.). The store distinguishes
  // env via the topicEnv tag.
  if (kind === "trigger") {
    // trigger is publish-only from the dashboard; if we ever receive one
    // (echo back), do nothing. Claimed so it isn't logged as unrouted.
    return true;
  }
  if (kind === "event") {
    const ev = payload as Partial<WineDetectEvent>;
    if (ev && typeof ev.cycle_id === "string" && ev.cycle_id.length > 0) {
      useBoothToastStore.getState().applyEvent(topicEnv, ev as WineDetectEvent);
    }
    return true;
  }
  if (kind === "heartbeat") {
    const hb = payload as Partial<WineHeartbeat>;
    if (hb && typeof hb.cycle_id === "string" && typeof hb.tick === "number") {
      useBoothToastStore.getState().applyHeartbeat(topicEnv, hb as WineHeartbeat);
    }
    return true;
  }
  if (kind === "cycle_end") {
    const ce = payload as Partial<WineCycleEnd>;
    if (ce && typeof ce.cycle_id === "string") {
      useBoothToastStore.getState().applyCycleEnd(topicEnv, ce as WineCycleEnd);
    }
    return true;
  }
  if (kind === "detection") {
    const f = payload as Partial<WineDetectionFrame>;
    if (
      f &&
      Array.isArray(f.detections) &&
      typeof f.frame_width === "number" && f.frame_width > 0 &&
      typeof f.frame_height === "number" && f.frame_height > 0
    ) {
      useBoothToastStore.getState().pushDetection(topicEnv, f as WineDetectionFrame);
    }
    return true;
  }
  return true;
}

/**
 * Route the new edge-redesign `demo/<thing>/<role>/<kind>` namespace into the
 * dashboard stores. Returns true when the topic was claimed (caller stops).
 *
 * Topics handled:
 *   - .../street/result    → useStreetAnalyticsStore (counts, detections)
 *   - .../booth/event      → useBoothToastStore.applyEvent
 *   - .../booth/heartbeat  → useBoothToastStore.applyHeartbeat
 *   - .../booth/cycle_end  → useBoothToastStore.applyCycleEnd
 *   - .../booth/detection  → useBoothToastStore.pushDetection
 *
 * Context filtering: messages from a thing/role that does not match the active
 * page context (BoothPage env, StreetPage page) are dropped silently — the
 * dashboard subscribes to all things via wildcard but only renders the active
 * page's data.
 */
export function routeThingTopic(topic: string, payload: unknown): boolean {
  const parsed = parseThingRoleTopic(topic);
  if (!parsed) return false;
  const { thing, role, kind } = parsed;
  // Booth topics drive the GLOBAL toast/modal redesign — they must pass
  // through regardless of which page is active. Other roles (street, etc.)
  // keep the activeContext gate.
  if (role !== "booth") {
    const ctx = useActiveContextStore.getState();
    if (ctx.thing !== thing || ctx.role !== role) return true; // claimed, dropped
  }

  if (role === "street" && kind === "result") {
    const r = payload as {
      detections?: Array<{
        label?: string;
        confidence?: number;
        bbox?: [number, number, number, number];
      }>;
      captured_at?: string;
      frame_width?: number;
      frame_height?: number;
      counts?: Record<string, number>;
      vehicle_total?: number;
      vehicle_counts?: Record<string, number>;
    };
    const ts = r.captured_at ?? new Date().toISOString();
    const epoch = Date.parse(ts) || Date.now();
    const fw = typeof r.frame_width === "number" && r.frame_width > 0 ? r.frame_width : 1;
    const fh = typeof r.frame_height === "number" && r.frame_height > 0 ? r.frame_height : 1;
    const ingest = useStreetAnalyticsStore.getState().ingestDetection;
    for (const det of r.detections ?? []) {
      if (!det.bbox) continue;
      const [x1, y1, x2, y2] = det.bbox;
      const cx = Math.max(0, Math.min(1, ((x1 + x2) / 2) / fw));
      const cy = Math.max(0, Math.min(1, ((y1 + y2) / 2) / fh));
      ingest({
        epoch_ms: epoch,
        cx,
        cy,
        label: det.label,
        confidence: det.confidence,
        bbox: det.bbox,
        frameW: fw,
        frameH: fh,
      });
    }
    const personCount = r.counts?.["person"] ?? 0;
    const vehicleTotal = r.vehicle_total ?? 0;
    const vehicleCountsRaw = r.vehicle_counts ?? {};
    useStreetAnalyticsStore.getState().ingestResult({
      person: personCount,
      vehicleTotal,
      vehicleCounts: {
        bicycle: vehicleCountsRaw["bicycle"] ?? 0,
        car: vehicleCountsRaw["car"] ?? 0,
        motorcycle: vehicleCountsRaw["motorcycle"] ?? 0,
        bus: vehicleCountsRaw["bus"] ?? 0,
        truck: vehicleCountsRaw["truck"] ?? 0,
      },
      epoch_ms: epoch,
    });
    return true;
  }

  // demo-street-narrator publishes Pegasus output here (Phase 2 new schema).
  // Route into useBoothInsightStore (narrative v2 schema).
  if (role === "street" && kind === "narrative") {
    const n = payload as {
      scene_label?: string;
      engagement_level?: string;
      service_state?: string;
      visitor_count_est?: number;
      staff_visible?: boolean;
      summary?: string;
      recommendation?: string;
      highlight?: string[];
      evidence?: string[];
      anomaly?: { label?: string; severity?: string } | null;
      trigger?: "periodic" | "dwell" | "burst";
      model_latency_ms?: number;
      t1?: string;
      timestamp?: string;
    };
    useBoothInsightStore.getState().applyResponse({
      scene_label: n.scene_label as never,
      engagement_level: (n.engagement_level as never) ?? "none",
      service_state: (n.service_state as never) ?? "unknown",
      visitor_count_est: n.visitor_count_est ?? 0,
      staff_visible: n.staff_visible ?? false,
      summary: n.summary ?? "",
      recommendation: n.recommendation ?? "",
      highlight: n.highlight ?? [],
      evidence: n.evidence ?? [],
      anomaly: (n.anomaly ?? null) as never,
      capturedAt: n.timestamp ?? n.t1 ?? new Date().toISOString(),
      latencyMs: n.model_latency_ms ?? 0,
      lastTrigger: n.trigger ?? "periodic",
    });
    return true;
  }

  // Zone metrics from edge-redesign Phase B+ (demo/<thing>/street/zone_metrics).
  if (role === "street" && kind === "zone_metrics") {
    useZoneMetricsStore.getState().apply(payload as ZoneMetricsSnapshot);
    return true;
  }

  if (role === "booth") {
    if (kind === "event") {
      const ev = payload as Partial<WineDetectEvent>;
      if (ev && typeof ev.cycle_id === "string" && ev.cycle_id.length > 0) {
        const env: "live" | "recorded" =
          thing === "nvr-live" ? "live" : "recorded";
        useBoothToastStore.getState().applyEvent(env, ev as WineDetectEvent);
      }
      return true;
    }
    if (kind === "heartbeat") {
      const hb = payload as Partial<WineHeartbeat>;
      if (hb && typeof hb.cycle_id === "string" && typeof hb.tick === "number") {
        const env: "live" | "recorded" =
          thing === "nvr-live" ? "live" : "recorded";
        useBoothToastStore.getState().applyHeartbeat(env, hb as WineHeartbeat);
      }
      return true;
    }
    if (kind === "cycle_end") {
      const ce = payload as Partial<WineCycleEnd>;
      if (ce && typeof ce.cycle_id === "string") {
        const env: "live" | "recorded" =
          thing === "nvr-live" ? "live" : "recorded";
        useBoothToastStore.getState().applyCycleEnd(env, ce as WineCycleEnd);
      }
      return true;
    }
    if (kind === "detection") {
      const f = payload as Partial<WineDetectionFrame>;
      if (
        f &&
        Array.isArray(f.detections) &&
        typeof f.frame_width === "number" && f.frame_width > 0 &&
        typeof f.frame_height === "number" && f.frame_height > 0
      ) {
        const env: "live" | "recorded" =
          thing === "nvr-live" ? "live" : "recorded";
        useBoothToastStore.getState().pushDetection(env, f as WineDetectionFrame);
      }
      return true;
    }
    if (kind === "trigger") {
      // publish-only echo — drop silently.
      return true;
    }
    // booth_wine_agent (Lambda) publishes analysis output under the same
    // thing-namespace prefix. Map `nvr-live`/`nvr-recorded` → boothEnv so the
    // store gating + HLS clip request work the same way the legacy
    // `demo/(live|recorded)/booth/...` route did.
    if (
      kind === "guide_card" ||
      kind === "agent_timeline" ||
      kind === "staff_notification"
    ) {
      const topicEnv: "live" | "recorded" | null =
        thing === "nvr-live" ? "live" : thing === "nvr-recorded" ? "recorded" : null;
      if (!topicEnv) return true;
      if (kind === "guide_card") {
        const gc = payload as GuideCardPayload;
        if (gc && gc.display_id) {
          useBoothToastStore.getState().applyGuideCard(topicEnv, gc);
        }
        return true;
      }
      if (kind === "agent_timeline") {
        const tl = payload as AgentTimelinePayload;
        if (tl && Array.isArray(tl.events)) {
          // payload.cycle_id 우선. 없으면 events[0].result.cycle_id (detect
          // step). 마지막 폴백으로 activeCycleId — 동시 cycle 처리 시 잘못된
          // cycle 에 step 이 attach 되어 toast 가 무한히 살아남는 버그를 막는다.
          const detectCycleId = (tl.events[0]?.result as { cycle_id?: string } | undefined)?.cycle_id;
          const cycleId = tl.cycle_id ?? detectCycleId
            ?? useBoothToastStore.getState().activeCycleId;
          if (cycleId) {
            const last = tl.events[tl.events.length - 1];
            if (last) {
              useBoothToastStore.getState()
                .applyAgentTimelineStep(topicEnv, cycleId, last);
            }
          }
        }
        return true;
      }
      if (kind === "staff_notification") {
        // staff_notification still gated by BoothPage env (legacy panel scope).
        const activeEnv = useBoothStore.getState().boothEnv;
        if (activeEnv !== topicEnv) return true;
        const n = payload as StaffNotification;
        if (n && n.alert_id) useBoothStore.getState().setStaffNotification(n);
        return true;
      }
    }
  }

  return true;
}

export function MqttProvider({ children }: { children: ReactNode }) {
  const clientRef = useRef<MqttClientLike | null>(null);
  const setStatus = useMqttStore((s) => s.setStatus);
  const pushAlert = useMqttStore((s) => s.pushAlert);
  const pushEvent = useMqttStore((s) => s.pushEvent);

  useEffect(() => {
    let cancelled = false;

    const bootstrap = async () => {
      let client: MqttClientLike;
      if (env.mqttMode === "live") {
        // In live mode we intentionally do NOT silently fall back to the mock
        // client. A mock fallback previously masked real connection problems
        // and fabricated person/vehicle line_crossing events that polluted
        // the Street dashboard counters.
        assertLiveConfig();
        const { createLiveMqttClient } = await import("../mqtt/client");
        try {
          client = await createLiveMqttClient(
            `dashboard-${Math.random().toString(36).slice(2, 10)}`,
          );
        } catch (err) {
          console.error(
            "[MqttProvider] live client failed — no fallback, status stays disconnected",
            err,
          );
          setStatus("disconnected");
          return;
        }
      } else {
        client = createMockMqttClient();
      }

      if (cancelled) {
        await client.disconnect().catch(() => {});
        return;
      }

      clientRef.current = client;
      useMqttClient.getState().setClient(client);

      client.onStatusChange((s) => setStatus(s));

      client.onMessage((topic, payload) => {
        // edge-redesign — `demo/<thing>/<role>/<kind>`. Try this first; if the
        // topic isn't in that namespace, fall through to the legacy routes.
        if (routeThingTopic(topic, payload)) return;

        // wine.select — open/heartbeat/close per active env
        if (routeWineTopic(topic, payload)) return;

        // Booth events — guide_card / agent_timeline are GLOBAL toast/modal
        // surfaces, so they pass through regardless of which page is active.
        // staff_notification still scopes to the BoothPage panel.
        const boothMatch = topic.match(/^demo\/(live|recorded)\/booth\/(guide_card|agent_timeline|staff_notification)$/);
        if (boothMatch) {
          const topicEnv = boothMatch[1] as "live" | "recorded";
          const kind = boothMatch[2];
          if (kind === "guide_card") {
            const gc = payload as GuideCardPayload;
            if (gc && gc.display_id) {
              useBoothToastStore.getState().applyGuideCard(topicEnv, gc);
            }
            return;
          }
          if (kind === "agent_timeline") {
            const tl = payload as AgentTimelinePayload;
            if (tl && Array.isArray(tl.events)) {
              const detectCycleId = (tl.events[0]?.result as { cycle_id?: string } | undefined)?.cycle_id;
              const cycleId = tl.cycle_id ?? detectCycleId
                ?? useBoothToastStore.getState().activeCycleId;
              if (cycleId) {
                const last = tl.events[tl.events.length - 1];
                if (last) {
                  useBoothToastStore.getState()
                    .applyAgentTimelineStep(topicEnv, cycleId, last);
                }
              }
            }
            return;
          }
          if (kind === "staff_notification") {
            const activeEnv = useBoothStore.getState().boothEnv;
            if (activeEnv !== topicEnv) return;
            const n = payload as StaffNotification;
            if (n && n.alert_id) useBoothStore.getState().setStaffNotification(n);
            return;
          }
        }

        // VLM compare (demo/test/street/vlm/{model_id}/{result|stat})
        const vlmModelRaw = parseVlmModelId(topic);
        const vlmKind = parseVlmTopicKind(topic);
        if (vlmModelRaw && vlmKind) {
          if (!(VLM_MODEL_IDS as readonly string[]).includes(vlmModelRaw)) {
            return;
          }
          const vlmModelId = vlmModelRaw as VlmModelId;
          if (vlmKind === "result") {
            const frame = adaptVlmResultPayload(payload);
            if (frame) {
              useVlmCompareStore.getState().ingestResult(vlmModelId, frame);
            }
          } else {
            const stat = adaptVlmStatPayload(payload);
            if (stat) {
              useVlmCompareStore.getState().ingestStat(vlmModelId, stat);
            }
          }
          return;
        }

        const alertType = parseAlertType(topic);
        if (alertType) {
          const a = payload as Alert & {
            subject?: "person" | "vehicle";
          };
          pushAlert({
            alert_type: a.alert_type as EventType,
            camera_id: a.camera_id ?? "",
            timestamp: a.timestamp ?? new Date().toISOString(),
            analysis_result: a.analysis_result ?? "",
          });
          const ctx = useActiveContextStore.getState();
          if (matchesLegacyCameraContext(a.camera_id ?? "", ctx)) {
            useStreetEventsStore.getState().push({
              kind: "alert",
              label: String(a.alert_type ?? "alert"),
              detail: (a.analysis_result ?? "").slice(0, 80),
              capturedAt: a.timestamp,
            });
          }
          if (
            alertType === "line_crossing" &&
            matchesLegacyCameraContext(a.camera_id ?? "", ctx)
          ) {
            let direction: "in" | "out" = "in";
            let vehicleClass: VehicleClass | undefined;
            try {
              const parsed = JSON.parse(a.analysis_result ?? "{}") as {
                direction?: "in" | "out";
                vehicle_class?: string;
              };
              if (parsed.direction === "out") direction = "out";
              if (
                parsed.vehicle_class &&
                (VEHICLE_CLASSES as readonly string[]).includes(
                  parsed.vehicle_class,
                )
              ) {
                vehicleClass = parsed.vehicle_class as VehicleClass;
              }
            } catch {
              /* ignore malformed */
            }
            useStreetAnalyticsStore.getState().ingestLineCrossing({
              subject: a.subject ?? "person",
              direction,
              vehicleClass,
            });
          }
          return;
        }

        // RTSP hot-reload status from com.demo.kvs.producer (Live + Recorded
        // NVRs). 5-part topic — must be checked BEFORE parseNvrCameraId, which
        // is permissive on prefix length and would otherwise claim it.
        if (parseNvrRtspStatusTopic(topic)) {
          try {
            const body = (typeof payload === "string"
              ? JSON.parse(payload)
              : payload) as {
                camera?: unknown;
                status?: unknown;
                applied_at?: unknown;
                error?: unknown;
              };
            if (body && typeof body.camera === "string") {
              useRtspStatusStore.getState().setStatus(body.camera, {
                status: body.status === "error" ? "error" : "applying",
                appliedAt: typeof body.applied_at === "number"
                  ? body.applied_at * 1000
                  : Date.now(),
                error: typeof body.error === "string" ? body.error : undefined,
              });
            }
          } catch {
            /* malformed payload — ignore */
          }
          return;
        }

        const statusDevice = parseNvrStatusTopic(topic);
        if (statusDevice) {
          const s = payload as NvrStatus;
          if (s && typeof s.device_id === "string") {
            useNvrStatusStore.getState().ingest(s);
          }
          return;
        }

        const camera = parseNvrCameraId(topic);
        if (camera) {
          // demo/nvr/<camera>/result → person bbox → visitor heatmap
          const ctx = useActiveContextStore.getState();
          if (topic.endsWith("/result") && matchesLegacyCameraContext(camera, ctx)) {
            const r = payload as {
              detections?: Array<{
                label?: string;
                confidence?: number;
                bbox?: [number, number, number, number];
              }>;
              captured_at?: string;
              frame_width?: number;
              frame_height?: number;
            };
            if (r.detections) {
              const ts = r.captured_at ?? new Date().toISOString();
              const epoch = Date.parse(ts) || Date.now();
              const ingestStreet =
                useStreetAnalyticsStore.getState().ingestDetection;
              const VEHICLE_SET = new Set<string>(VEHICLE_CLASSES);
              // The producer publishes the source frame's pixel dimensions
              // alongside its detections (com.demo.nvr.traffic.analyzer
              // 1.0.1+). Use them when present; fall back to a
              // max-extent estimate for older producers that did not.
              let normX: number;
              let normY: number;
              if (
                typeof r.frame_width === "number" && r.frame_width > 2 &&
                typeof r.frame_height === "number" && r.frame_height > 2
              ) {
                normX = r.frame_width;
                normY = r.frame_height;
              } else {
                let maxX = 1;
                let maxY = 1;
                for (const det of r.detections) {
                  if (!det.bbox) continue;
                  const [, , x2, y2] = det.bbox;
                  if (x2 > maxX) maxX = x2;
                  if (y2 > maxY) maxY = y2;
                }
                normX = maxX > 2 ? Math.max(maxX, 640) : 1;
                normY = maxY > 2 ? Math.max(maxY, 360) : 1;
              }
              for (const det of r.detections) {
                if (!det.bbox) continue;
                const isPerson = det.label === "person";
                const isVehicle =
                  typeof det.label === "string" && VEHICLE_SET.has(det.label);
                if (!isPerson && !isVehicle) continue;
                const [x1, y1, x2, y2] = det.bbox;
                const cx = Math.max(0, Math.min(1, ((x1 + x2) / 2) / normX));
                const cy = Math.max(0, Math.min(1, ((y1 + y2) / 2) / normY));
                ingestStreet({
                  epoch_ms: epoch,
                  cx,
                  cy,
                  label: det.label,
                  confidence: det.confidence,
                  bbox: det.bbox,
                  frameW: normX,
                  frameH: normY,
                });
              }
              const counts = (payload as { counts?: Record<string, number> })
                .counts ?? {};
              const vehicleTotal =
                (payload as { vehicle_total?: number }).vehicle_total ?? 0;
              const vehicleCountsRaw =
                (payload as { vehicle_counts?: Record<string, number> })
                  .vehicle_counts ?? {};
              const vehicleCounts = {
                bicycle: vehicleCountsRaw["bicycle"] ?? 0,
                car: vehicleCountsRaw["car"] ?? 0,
                motorcycle: vehicleCountsRaw["motorcycle"] ?? 0,
                bus: vehicleCountsRaw["bus"] ?? 0,
                truck: vehicleCountsRaw["truck"] ?? 0,
              };
              const personCount = counts["person"] ?? 0;
              useStreetAnalyticsStore.getState().ingestResult({
                person: personCount,
                vehicleTotal,
                vehicleCounts,
                epoch_ms: epoch,
              });
              useStreetEventsStore.getState().push({
                kind: "result",
                label: "result",
                detail: `p=${personCount} v=${vehicleTotal}`,
                capturedAt: r.captured_at,
              });
              // Mirror YOLO result into the VLM compare store so the Lab page
              // can render YOLO as the 4th slot alongside the 3 VLM models.
              const yoloFrame = adaptYoloResultPayload(payload);
              if (yoloFrame) {
                useVlmCompareStore.getState().ingestResult("yolo11x", yoloFrame);
              }
            }
            return;
          }
          // demo/nvr/<camera>/event → stored as generic nvr event
          const e = payload as NvrEvent;
          pushEvent({
            camera_id: camera,
            event_type: e.event_type,
            captured_at: e.captured_at ?? new Date().toISOString(),
            metadata: e.metadata,
          });
          if (matchesLegacyCameraContext(camera, ctx)) {
            useStreetEventsStore.getState().push({
              kind: "event",
              label: String(e.event_type ?? "event"),
              detail: JSON.stringify(e.metadata ?? {}).slice(0, 80),
              capturedAt: e.captured_at,
            });
          }
          return;
        }
      });

      try {
        await client.connect();
        for (const topic of SUBSCRIBE_TOPICS) {
          await client.subscribe(topic);
        }
        for (const topic of VLM_COMPARE_SUBSCRIBE_TOPICS) {
          await client.subscribe(topic);
        }
      } catch (err) {
        console.error("[MqttProvider] connect/subscribe failed", err);
      }
    };

    void bootstrap();

    return () => {
      cancelled = true;
      useMqttClient.getState().setClient(null);
      clientRef.current?.disconnect().catch(() => {});
      clientRef.current = null;
    };
  }, [setStatus, pushAlert, pushEvent]);

  return <>{children}</>;
}
