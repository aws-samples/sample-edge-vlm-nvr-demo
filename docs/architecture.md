# Architecture

Hybrid edge–cloud real-time video analytics demo for the AWS Summit Seoul 2026 Industry Village: PoE cameras → NVR (IoT Greengrass edge ML) → KVS / IoT Core → Lambda + Bedrock VLMs → live dashboard and SNS alerts — with **zero video persistence** end to end.

Companion docs: [Edge layer](./edge.md) · [Cloud layer](./cloud.md) · [Dashboard](./dashboard.md) · [Operations](./operations.md) · [Install guide](./INSTALL.md)

## System overview

The demo proves AWS-based video AI for field scenarios (retail store, event booth). Edge ML runs on an NVR next to the cameras; only compact events, metrics, and short in-memory clips leave the device. Cloud VLMs (TwelveLabs Pegasus 1.2 for video, Anthropic Claude for still images) turn those clips into human-readable narratives that stream to a React dashboard over MQTT.

### Demo scenarios

| Scenario | Input | What it shows |
|---|---|---|
| Street vision insight (Live) | Walkway camera in front of the booth | YOLO11l + ByteTrack zone metrics, Pegasus narrative: passers-by vs. engaged visitors, staffing gaps |
| Booth wine assistance (Live) | Wine-corner camera | Bottle-movement detection → 10 s clip → Pegasus "does the customer need help?" → staff notification |
| Pre-recorded fallback | Looped recorded video on a second NVR | Identical pipeline, controlled input for demo reliability |

The live and recorded pipelines are the same code; only the IoT Thing name differs (`nvr-live` vs `nvr-recorded`), which prefixes every MQTT topic and isolates the two environments.

### Operating topology

| Item | Value |
|---|---|
| Region | `ap-northeast-2` (Seoul) |
| Account | `<AWS_ACCOUNT_ID>` |
| IoT Things | `nvr-live` (live cameras), `nvr-recorded` (looped video) |
| Thing Group | `demo-nvr-group` (deployment target) |
| Artifacts bucket | `demo-nvr-artifacts-<AWS_ACCOUNT_ID>-ap-northeast-2` |

### Core constraints

- **C-01 Zero persistence** — video never touches durable storage. RAM ring buffers, Lambda memory, GPU frames, and 1-hour-retention KVS streams only. See [Zero-persistence design](#zero-persistence-design).
- **C-02 AWS-first** — IoT Greengrass, KVS, Bedrock, Lambda, SNS, DynamoDB, IoT Core. The only external model is TwelveLabs Pegasus 1.2 (no comparable video VLM on Bedrock at design time; it is invoked through Bedrock).
- **C-03 Unreliable venue network** — edge inference is self-contained offline; cloud calls degrade gracefully instead of blocking the pipeline.
- **C-04 Demo stability over features** — manual triggers to avoid false positives, degraded-payload fallbacks so the dashboard never goes silent, and the recorded NVR as a full fallback path.

### High-level diagram

```
┌──────────────────────────── Edge (NVR, Greengrass) ────────────────────────────┐
│  PoE cam ──RTSP──▶ com.demo.nvr.street.analyze 1.0.0                           │
│                    ├─ YOLO11l + ByteTrack, 5-zone metrics (5 s) ──▶ IoT Core   │
│                    ├─ narrative triggers (15 s / dwell / burst)                │
│                    │    └─ RAM clip [T-5,T+5] ──▶ demo-street-narrator (invoke)│
│                    ├─ aiortc WebRTC MASTER ──▶ KVS signaling                   │
│                    └─ raw snapshot (300 s) ──▶ S3 snapshots/{thing}/latest.jpg │
│  PoE cam ──RTSP──▶ com.demo.wine.select 1.0.0                                  │
│                    ├─ YOLO11l bottle tracking, RAM MP4 ring buffer             │
│                    ├─ wine_moved ─▶ clip ──▶ demo-booth-wine-agent (invoke)    │
│                    ├─ WebRTC MASTER + kvssink ──▶ KVS                          │
│  booth cams ─RTSP─▶ com.demo.nvr.kvs.producer 1.0.0 ──▶ KVS PutMedia           │
└────────────────────────────────────┬───────────────────────────────────────────┘
                                     │
        ┌──────────────┬─────────────┴───────────────┬──────────────┐
        ▼              ▼                             ▼              ▼
   IoT Core (MQTT)   KVS (streams + WebRTC)     Lambda direct    S3 (1 snapshot)
        │              │                             ▼
        │              │        demo-street-narrator ─▶ demo-vlm-gateway ─▶ Bedrock
        │              │        demo-booth-wine-agent ─────────────────────▶ (Pegasus /
        │              │        demo-zones-calibrator ──────────────────────▶  Claude)
        │              │                             │
        ▼              ▼                             ▼ IoT publish (JSON only)
┌────────────────────────── Dashboard (React, S3 + CloudFront) ──────────────────┐
│  /live/street  /live/booth  /recorded/street  /recorded/booth                  │
│  /admin  /reference                                                            │
│  MQTT over WSS ◀── IoT Core     WebRTC viewer ◀── KVS signaling     HLS ◀── KVS│
└─────────────────────────────────────────────────────────────────────────────────┘
```

## Components at a glance

### Edge (Greengrass components)

All components follow a single-version policy: exactly one `artifacts/1.0.0/` + `recipes/1.0.0.yaml` per component, promoted in place.

| Component | Version | Role |
|---|---|---|
| `com.demo.nvr.street.analyze` | 1.0.0 | RTSP capture, YOLO11l + ByteTrack, 5-zone metrics, narrative triggers, RAM ring buffer, WebRTC MASTER, raw-frame snapshot upload |
| `com.demo.wine.select` | 1.0.0 | YOLO11l person + bottle tracking, in-RAM 3 Mbps fragmented-MP4 ring buffer, wine_moved detection, direct Lambda invoke, WebRTC MASTER, kvssink branch |
| `com.demo.nvr.kvs.producer` | 1.0.0 | Multi-camera RTSP → KVS PutMedia (GStreamer `rtspsrc → rtph264depay → h264parse → kvssink`); also ships `/opt/bin/ffmpeg` used by the other components |

### Cloud (Lambda)

| Function | Role |
|---|---|
| `demo-street-narrator` | Thin shim: edge entry point, delegates synchronously to the VLM gateway; `reserved_concurrent_executions=1` serializes all video→Pegasus calls (Pegasus 1.2 rejects concurrent invocations); publishes a degraded narrative if the gateway is unreachable |
| `demo-vlm-gateway` | Single gate for all VLM calls: validate → route → invoke → normalize → cascade (max 1) → cost metering → emit; also exposed as `POST /vlm/analyze` |
| `demo-vlm-cost-aggregator` | DynamoDB stream consumer on `demo-vlm-usage`; publishes running cost to `demo/{thing}/street/model_cost` |
| `demo-booth-wine-agent` | 5-step wine agent (detect → observe → fetch_clip → analyze → notify); invokes Pegasus directly; publishes guide card / staff notification / timeline |
| `demo-admin-api` | Cognito-protected NVR config, Greengrass deployments, presets, event counts |
| `demo-admin-cameras-api` | Cognito-protected RTSP hot-reload (`PUT .../cameras/{name}/rtsp`) |
| zones calibrator (CDK-managed name) | `POST /api/zones/{snapshot,suggest,apply}` — Claude Sonnet vision zone proposal + Greengrass deployment |
| `demo-alert-handler` | `demo-events` stream → SNS fan-out + `demo-alerts` write |
| `demo-dashboard-push` | `demo-alerts` stream → IoT publish `demo/alert/{alert_type}` |
| `demo-rest-api` | Read API over events / counts / alerts tables |
| `demo-cameras-api` | KVS ListStreams + HLS streaming-session URLs (`demo-` stream prefix, 1 h sessions) |

### Models

| Model | Used for |
|---|---|
| TwelveLabs Pegasus 1.2 (`twelvelabs.pegasus-1-2-v1:0`, via Bedrock) | All video-clip analysis (street, booth wine) |
| Claude Sonnet 4.6 (`global.anthropic.claude-sonnet-4-6` inference profile) | Still-image zone suggestion |
| Claude Haiku 4.5 | Gateway cascade second opinion on keyframe images |

### Storage, messaging, video

| Resource | Names |
|---|---|
| DynamoDB | `demo-events`, `demo-counts`, `demo-alerts`, `demo-booth-interactions`, `demo-vlm-usage` (30-day TTL, streams enabled where consumed) |
| SNS | `demo-staff-alert`, `demo-security-alert`, `demo-safety-alert` |
| KVS streams | `demo-street-live`, `demo-street-recorded`, `demo-booth-bar-live`, `demo-booth-bar-recorded` — all `DataRetentionInHours=1` |
| KVS signaling channels | `nvr-live-street-signaling`, `nvr-live-booth-signaling`, `nvr-recorded-street-signaling`, `nvr-recorded-booth-signaling` (per-thing/role), plus `demo-street-signaling`, `demo-nvr-live-traffic`, `demo-nvr-recorded-traffic` |
| SSM | `/demo/vlm/override/{thing}/{task}` — dashboard-set model override read by the gateway router |

### MQTT topic map

Topic schema: `demo/<thing>/<role>/<kind>` with `<thing>` ∈ {`nvr-live`, `nvr-recorded`}. The dashboard subscribes with `+` wildcards and routes by parsing the topic (`dashboard/src/mqtt/topics.ts`).

| Topic | Cadence / trigger | Content |
|---|---|---|
| `demo/{thing}/street/zone_metrics` | 5 s | Zone occupancy, dwell, line-pass, funnel metrics |
| `demo/{thing}/street/narrative` | 15 s periodic + rule triggers | VLM narrative (published by the gateway) |
| `demo/{thing}/street/model_cost` | on usage-table writes | Aggregated VLM cost |
| `demo/{thing}/street/detection` | ~1 Hz | YOLO bbox stream (overlay) |
| `demo/{thing}/street/event`, `.../result` | event | Generic / legacy street events |
| `demo/{thing}/booth/event` | wine_moved | Detection metadata |
| `demo/{thing}/booth/guide_card` | agent completion | 4-line visitor guidance card |
| `demo/{thing}/booth/staff_notification` | agent completion (confidence-gated) | Staff terminal alert |
| `demo/{thing}/booth/agent_timeline` | during agent run | 5-step tool-call trace |
| `demo/{thing}/booth/heartbeat` / `detection` / `cycle_end` / `trigger` | 10 s / ~2 Hz / cycle / manual | Health, bboxes, cycle end, dashboard-initiated trigger |
| `demo/{thing}/cmd/narrate` | manual | On-demand narrative command to the edge |
| `demo/alert/{alert_type}` | alert pipeline | Fan-out to dashboard (`staff` / `security` / `safety`) |
| `demo/nvr/{device}/status`, `demo/nvr/{device}/status/rtsp` | status | Device health, RTSP hot-reload progress |

`demo/wine/booth-bar-{env}/*` legacy aliases are still dual-published by `wine.select` for backward compatibility.

## End-to-end data flows

### 1. Street narrative

```
RTSP ─▶ street.analyze: capture → YOLO11l+ByteTrack → ┬─ zone_metrics (5 s) ─▶ IoT
                                                      ├─ RAM ring buffer (12 chunks)
                                                      └─ triggers: periodic 15 s │ zone_dwell ≥10 s │ line_burst ≥5   (30 s cooldown)
trigger ─▶ clip [T-5,T+5] → base64 ─▶ demo-street-narrator (RequestResponse, concurrency=1)
        ─▶ demo-vlm-gateway: validate → route(street_insight,video → Pegasus) → remux → invoke
           → normalize → cascade? → cost record (demo-vlm-usage) → publish demo/{thing}/street/narrative
```

- **Zone model (5 zones, normalized 0..1 coordinates).** `zone_engage` (booth front) sits at the **bottom** of the frame, closest to the camera, flanked by `zone_approach_left` / `zone_approach_right`; `zone_aware` is the far walkway band at the top; `zone_staff` marks the staff counter. Funnel: pass → approach → engage. Key signal: `zone_engage` occupied while `zone_staff` is empty → service gap. Default polygons are hardcoded fallbacks; operators replace them via [zone recalibration](#3-zone-recalibration).
- **Derived metrics** (60 s rolling window):

```
engagement_rate_60s     = entered(approach_left + approach_right) / passed_through(zone_aware)
median_dwell_approach_s = median dwell across both approach zones
peak_concurrent_60s     = max of de-duplicated active tracks (true rolling window)
```

Each zone also reports `active_dwells_s` / `longest_active_dwell_s` so the dashboard can flag waiting-but-unattended visitors.

- **Gateway routing policy** (`vlm_gateway/router.py`): `street_insight`+video → Pegasus; `safety`+video → Pegasus; `zone_suggest`+image → Claude Sonnet. A per-`{thing,task}` SSM override can force a provider when the input kind is compatible.
- **Cascade** — at most one escalation per request: if the first result is degraded or low-confidence (`scene_label`/`service_state` unknown, or warn/danger anomaly), and **only if the request carries a keyframe `image_b64`**, the gateway re-asks Claude Haiku with that keyframe and adopts the second result when it parses cleanly. Without a keyframe the first result stands.
- **Failure containment (C-04)** — every pipeline error becomes a `degraded_reason` narrative rather than silence; if the shim cannot reach the gateway at all, the shim itself publishes a degraded payload to the same topic.
- **Cost metering** — every invocation is written to `demo-vlm-usage` (30-day TTL); the stream-driven aggregator publishes running totals to `demo/{thing}/street/model_cost`. CloudWatch alarms watch gateway invocation volume and errors.

Narrative payload (fields from the `StreetInsight` DTO):

```json
{
  "thing": "nvr-live", "role": "street", "task": "street_insight",
  "trigger": "periodic", "t0": "...", "t1": "...", "request_id": "uuid-...",
  "scene_label": "browsing", "engagement_level": "medium", "service_state": "gap",
  "visitor_count_est": 3, "staff_visible": false,
  "summary": "Two visitors are examining the demo table; no staff nearby.",
  "recommendation": "Send a staff member to the booth front",
  "highlight": ["Two visitors lingering at the booth front", "No staff visible"],
  "evidence": [], "anomaly": null,
  "model": "twelvelabs.pegasus-1-2-v1:0", "model_latency_ms": 2300,
  "usd_estimated": 0.002, "cascaded": false
}
```

### 2. Booth wine cycle

```
RTSP ─▶ wine.select (3 threads: capture 30 fps │ inference 2–5 Hz │ relay/WebRTC)
        bottle moved (≥30 px, 2 consecutive frames) → wait 10 s → cycle cooldown 30 s
        └─ ring-buffer slice [T-5,T+5] → base64 ─▶ demo-booth-wine-agent (direct invoke)
demo-booth-wine-agent: detect → observe → fetch_clip → analyze (Pegasus) → notify
        ├─ demo/{thing}/booth/agent_timeline   (each step, live)
        ├─ demo/{thing}/booth/guide_card       (always — fallback card on parse failure)
        └─ demo/{thing}/booth/staff_notification (only if confidence ≥ 0.3)
```

- Capture / inference / relay run as **separate threads** so YOLO latency cannot cap the WebRTC frame rate.
- The clip travels **in the invoke payload** (no KVS round-trip on this path); a legacy IoT-rule fallback can still fetch from KVS when `clip_b64` is absent.
- Duplicate suppression: a cycle row (30 s TTL) in `demo-booth-interactions` claims each event; completed interactions are stored as metadata rows (30-day TTL).
- Guide card fields: `situation`, `behavior`, `estimate`, `action`, `urgency` (+ `picked_wine`, `engagement`, `confidence`) — e.g. situation "Customer is comparing two wines", behavior "Picked bottles up and put them back for ~12 s", estimate "Needs help deciding", action "Recommend sending the wine specialist".
- The dashboard `/live/booth` page shows camera strip + guide card + agent timeline (or a staff-terminal view), with a `TestTriggerButton` publishing to `demo/{thing}/booth/trigger` as the manual, false-positive-proof path.

### 3. Zone recalibration

```
street.analyze ── every 300 s ──▶ s3://demo-nvr-artifacts-.../snapshots/{thing}/latest.jpg
                                   (raw pre-overlay frame, single object, overwritten)
Admin page ─▶ POST /api/zones/snapshot  → returns that frame as image_b64
           ─▶ POST /api/zones/suggest   → Claude Sonnet vision → zone polygons + line_pass
           (operator reviews/edits polygons in the UI)
           ─▶ POST /api/zones/apply     → validation → Greengrass CreateDeployment
                                          (configuration update on demo-nvr-group)
           → street.analyze restarts with the new polygons and draws them into
             every annotated WebRTC frame (edge-side single source of truth)
```

All three routes are Cognito-authenticated. The suggest step calls Claude Sonnet directly with a constrained JSON-only prompt; responses are schema-validated before they can reach a deployment.

### 4. Admin control

- **NVR configuration** — `GET/PUT /admin/nvr/config` reads and redeploys the camera JSON of the managed components via Greengrass deployments to `demo-nvr-group`; `GET /admin/nvr/deployments` and `/admin/nvr/deployment/{id}` expose rollout status; presets (`POST /admin/nvr/presets/{name}/apply`) merge canned configurations.
- **RTSP hot reload** — `PUT` on the admin cameras API publishes a reload command over MQTT; the edge `rtsp_reload_listener` swaps the RTSP source without a full redeploy and reports progress on `demo/nvr/{device}/status/rtsp`.
- **Model override** — the dashboard writes `/demo/vlm/override/{thing}/{task}` in SSM; the gateway router honors it per request when compatible with the input kind.
- **Event counters** — `GET /admin/nvr/events/counts` serves rolling event-type counts from DynamoDB.
- **Alert chain** — writes to `demo-events` flow through its stream to `demo-alert-handler`, which fans out to the SNS topics and records into `demo-alerts`; that table's stream drives `demo-dashboard-push`, which publishes `demo/alert/{alert_type}` for on-screen toasts.

All admin routes sit behind a Cognito user pool authorizer on API Gateway.

### 5. Live video (WebRTC / KVS)

Two delivery paths, both fed by the same cameras:

| Path | Producer | Consumer | Purpose |
|---|---|---|---|
| WebRTC (sub-second) | `street.analyze` / `wine.select` run aiortc **MASTER** on the per-thing/role KVS signaling channels (e.g. `nvr-live-street-signaling`) | Dashboard viewer hook (`useStreetWebrtcViewer`) | Primary live view; frames already carry zone-polygon and bbox overlays drawn on the edge |
| KVS PutMedia + HLS | `kvs.producer` (booth cameras) and the `wine.select` kvssink branch → `demo-street-*` / `demo-booth-bar-*` streams | `demo-cameras-api` issues `GetHLSStreamingSessionURL` (1 h sessions) → `HlsPlayer` | Secondary/HLS view and any archived-within-1-hour access |

Camera→NVR traffic is LAN-only RTSP, so venue internet outages do not disturb edge inference; WebRTC and KVS sessions reconnect when connectivity returns. A watchdog restarts the wine kvssink subprocess if the GStreamer pipeline dies.

## Zero-persistence design

Video bytes must never reach durable storage. Enforcement points:

| Location | Allowed form | Bound |
|---|---|---|
| Edge ring buffers | RAM-only fragmented MP4 (ffmpeg `frag_keyframe+empty_moov` to a pipe) | Fixed-size circular buffer; oldest chunks overwritten |
| Clip handoff | Base64 in the Lambda invoke payload | Released (`del` / `= None`) immediately after use on both sides |
| Lambda processing | In-memory decode → remux → VLM call | Buffers dropped in `finally`; no `/tmp` files; ffmpeg reads/writes pipes only |
| KVS streams | Managed retention | `DataRetentionInHours=1` on all four streams |
| GPU memory | Frames during inference | Freed after each inference pass |

Forbidden and absent by design: S3 video clips, EBS/EFS/local-disk video files, and the KVS S3 sink connector. DynamoDB rows and IoT/SNS payloads carry JSON metadata only.

**Single exception** — the calibration snapshot: one raw pre-overlay JPEG per thing at `snapshots/{thing}/latest.jpg`, overwritten every 300 s, used exclusively by the zone-recalibration flow. It is a still image, never video, and only the latest object exists.

Payload size guards back this up at the gateway (`image_b64` ≤ 8 MB, `clip_b64` ≤ 7 MB base64, fail-closed validation), keeping clips small enough to live and die inside Lambda memory.

## Related documents

- [Edge layer details](./edge.md) — Greengrass components, recipes, device provisioning
- [Cloud layer details](./cloud.md) — Lambda internals, gateway rules, IAM scoping
- [Dashboard](./dashboard.md) — pages, stores, MQTT wiring, WebRTC viewer
- [Operations](./operations.md) — deployment, runbooks, troubleshooting
- [Install guide](./INSTALL.md) — fresh-account end-to-end setup
