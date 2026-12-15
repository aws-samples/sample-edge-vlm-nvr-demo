# Dashboard (React SPA)

The dashboard is a single-page React application that renders live edge
telemetry (MQTT over WebSocket), sub-second WebRTC video from Kinesis Video
Streams, and the booth/street demo scenarios. It is hosted on
S3 + CloudFront by the `DemoDashboard` stack.

**Stack**: React 19 · TypeScript · Vite · Zustand 5 · Tailwind CSS ·
`sonner` (toasts) · `mqtt` (mqtt.js 5) · `amazon-kinesis-video-streams-webrtc`
2.8 · `hls.js` · `amazon-cognito-identity-js` (admin SRP login).

Related docs: [architecture.md](./architecture.md) ·
[edge.md](./edge.md) · [cloud.md](./cloud.md) ·
[INSTALL.md](./INSTALL.md) (build & deploy).

## 1. Routes

`App.tsx` defines the route tree (react-router v7):

```
/  → redirect → /live/street
├─ /live               (LiveLayout)
│  ├─ /live/street     StreetPage(env="live")
│  └─ /live/booth      BoothPage(env="live")
├─ /recorded           (RecordedLayout)
│  ├─ /recorded/street   StreetPage(env="recorded")
│  └─ /recorded/booth    BoothPage(env="recorded")
├─ /admin              AdminPage (Cognito login)
├─ /reference          ReferencePage (self-running slide deck)
└─ *                   → redirect → /live/street
```

Legacy paths (`/test/*`) redirect to their `/recorded/*`
equivalents.

| Page | Responsibility | Mount side effects |
|---|---|---|
| **StreetPage** | WebRTC video + zone occupancy + Pegasus narrative feed | sets `useActiveContextStore` to `{ thing, role: "street" }`; resets insight/zone stores on unmount |
| **BoothPage** | Debug list of recent wine cycles (toast/modal do the real UX) | sets `useBoothStore.boothEnv` and active context `{ thing, role: "booth" }` |
| **AdminPage** | 5 tabs: Cameras / NVR Control / Deployments / Event Counts / Zones | requires Cognito User Pool session |
| **ReferencePage** | 13-slide architecture deck shown between demos | static |

Three globals mount outside the router in `App.tsx`:

1. **MqttProvider** — single MQTT connection + all topic routing
   (`src/providers/MqttProvider.tsx`).
2. **BoothEventModal** — wine-cycle modal, opened from any route via
   `useBoothToastStore.modalCycleId`.
3. **Toaster (sonner)** — top-right toast stack.

`ViewEnvSync` watches the URL and sets `useViewEnvStore.viewEnv` to
`"live"` under `/live/*`, `"recorded"` under `/recorded/*`, else `null` —
this drives booth-toast filtering (§4). A 60 s interval calls
`useBoothToastStore.gcCycles()` to drop cycles older than 5 minutes
(hard cap 32 cycles).

## 2. MQTT over WSS (Cognito guest identity)

`src/mqtt/client.ts` connects the browser to AWS IoT Core without any
user login:

1. `GetId` against the Cognito **Identity Pool**
   (`VITE_COGNITO_IDENTITY_POOL_ID`) → guest identity + temporary
   credentials.
2. `AttachPrincipalPolicy` attaches the IoT policy
   `demo-dashboard-iot-policy` to the identity. The v2 `AttachPolicy` API
   silently no-ops for Cognito identity principals, so the legacy v1 call
   is required — otherwise MQTT CONNECT closes with code 1005.
3. A SigV4-presigned URL is built for
   `wss://<VITE_IOT_ENDPOINT>/mqtt` (service `iotdevicegateway`; the
   session token is appended *after* signing).
4. `mqtt.js` connects with QoS 1 subscriptions, keepalive 30 s,
   reconnect every 5 s.

In live mode there is **no silent fallback to the mock client** — a failed
connection leaves status `disconnected` (a mock fallback previously masked
real problems with fabricated events). `assertLiveConfig()` throws upfront
if `VITE_MQTT_MODE=live` but the identity pool or IoT endpoint is unset.

## 3. Topic routing (MqttProvider)

The provider subscribes once with wildcards and routes by parsing topics.

**Thing-scoped namespace** (`demo/<thing>/<role>/<kind>`, the current
edge schema):

```
demo/+/booth/{event,trigger,heartbeat,cycle_end,detection,
              guide_card,agent_timeline,staff_notification}
demo/+/street/{result,event,detection,narrative,zone_metrics}
```

**Legacy namespaces** (kept for compatibility): `demo/wine/+/{event,
heartbeat,cycle_end,detection}`, `demo/(live|recorded)/booth/...`,
`demo/alert/+`, `demo/nvr/+/{event,result,status}`,
`demo/nvr/+/status/rtsp`, `demo/nvr/+/traffic_analysis`,
`demo/dashboard/update`, and the VLM-compare lab topics
`demo/test/street/vlm/+/{result,stat}`.

`onMessage` tries routers in order; the first one to claim the topic wins:

| # | Router | Topics | Target store |
|---|---|---|---|
| 1 | `routeThingTopic` | `demo/<thing>/<role>/<kind>` | street → `useStreetAnalyticsStore` / `useZoneMetricsStore` / `useBoothInsightStore`; booth → `useBoothToastStore`, `useBoothStore` |
| 2 | `routeWineTopic` | `demo/wine/booth-bar-<env>/*` | `useBoothToastStore` |
| 3 | legacy booth regex | `demo/(live\|recorded)/booth/*` | `useBoothToastStore`, `useBoothStore` |
| 4 | VLM compare | `demo/test/street/vlm/...` | `useVlmCompareStore` |
| 5 | alert | `demo/alert/<type>` | `useMqttStore.pushAlert`, line-crossings → `useStreetAnalyticsStore` |
| 6 | RTSP status (5-part, checked before #7) | `demo/nvr/<device>/status/rtsp` | `useRtspStatusStore` |
| 7 | NVR status | `demo/nvr/<device>/status` | `useNvrStatusStore` |
| 8 | legacy NVR result/event | `demo/nvr/<camera>/{result,event}` | `useStreetAnalyticsStore`, `useStreetEventsStore` |

**Context filtering** — the two roles behave differently by design:

- **Booth topics are global.** Wine-cycle toasts must be able to appear on
  any route (street, admin, ...), so `routeThingTopic` does *not* gate
  `role === "booth"` on the active page. Env separation happens later:
  `shouldEmit()` in `useBoothToastStore` compares the cycle env against
  `useViewEnvStore.viewEnv` (`/live/*` shows LIVE cycles, `/recorded/*`
  shows REC cycles, `/admin` shows both).
- **Street topics are page-scoped.** Messages whose `<thing>/<role>` does
  not match `useActiveContextStore` are claimed and dropped, so
  `/live/street` never accumulates `nvr-recorded` data.
- **`staff_notification` stays BoothPage-scoped** (legacy staff panel):
  gated on `useBoothStore.boothEnv`.

## 4. Zustand stores

| Store | Responsibility |
|---|---|
| `useBoothToastStore` | Wine-cycle state machine, toast lifecycle, detection ring (30 s), modal state, HLS clip request |
| `useStreetAnalyticsStore` | Person/vehicle counts, bbox stream, 16×9 heatmap grid, sparkline buckets |
| `useZoneMetricsStore` | Zone occupancy/dwell funnel; merges the edge 5-zone payload (`zone_aware`, `zone_approach_left/right`, `zone_engage`, `zone_staff`) into a 4-zone view (`zone_approach` = left + right); engagement sparkline |
| `useBoothInsightStore` | Pegasus street narratives (scene label, engagement, recommendation, history) |
| `useStreetEventsStore` | Rolling street event feed (results, alerts, zone dwells) |
| `useActiveContextStore` | `{ thing, role }` of the mounted page — MQTT gate |
| `useViewEnvStore` | URL-derived env scope for toast filtering |
| `useBoothStore` | Legacy booth panel state (`boothEnv`, staff notifications) |
| `useMqttStore` / `useMqttClient` | Connection status, alert/event log, publish handle |
| `useNvrStatusStore` | NVR device health (CPU/memory) from `demo/nvr/+/status` |
| `useRtspStatusStore` | RTSP hot-reload status (`applying`/`error`) |
| `useVideoClockStore` | Video-time clock (see §6) |
| `useVlmCompareStore` | Reference-lab 3-way VLM comparison + YOLO mirror |
| `useZoneCalibrate` | Admin zone-recalibration flow state |
| `useAuth` | Cognito User Pool SRP session for `/admin` |

### Wine-cycle state machine (`useBoothToastStore`)

```
detected   T+0   edge YOLO saw ≥30 px bottle motion   (booth/event)
observing  T+1…  1 Hz heartbeats, engagement tracking (booth/heartbeat)
uploading  T+10  edge slices ring buffer, invokes booth_wine_agent (cycle_end)
fetching         Lambda published its fetch_clip step  (agent_timeline)
analyzing        Pegasus + Claude analysis running     (agent_timeline)
ready            guide_card published — modal available
skipped          dedupe / low engagement / superseded by a newer cycle
dismissed        user opened and closed the modal
```

**Single-active-toast invariant**: the edge cooldown (30 s) is shorter than
a worst-case Pegasus round trip, so cycles can overlap in the cloud. When a
new cycle starts, in-flight toasts are dismissed and their cycles marked
`skipped`; `ready` cycles are preserved so the modal can still be opened.

Toast durations are finite so nothing survives forever: detected 4 s,
observing 12 s, uploading/fetching 30 s, analyzing 45 s, ready 10 s
(12 s in fallback mode), skipped 4 s. On `ready` with `clip_start`/`clip_end`
the store requests an HLS clip session (`GET /cameras/{stream}/hls`) for
replay inside `BoothEventModal`.

## 5. WebRTC viewer

`src/webrtc/useStreetWebrtcViewer.ts` wraps the KVS WebRTC SDK as a viewer:

1. **Classic-flow credentials** — `GetOpenIdToken` +
   `AssumeRoleWithWebIdentity` against `VITE_GUEST_ROLE_ARN`. Cognito's
   enhanced flow injects a service allowlist that *excludes* `kinesisvideo`,
   so the classic flow is required (the stack sets
   `allow_classic_flow=True` to match).
2. `DescribeSignalingChannel` → `GetSignalingChannelEndpoint`
   (WSS + HTTPS, role VIEWER) → `GetIceServerConfig` (+ the regional KVS
   STUN server).
3. `RTCPeerConnection` with a `recvonly` video transceiver; SDP offer over
   the signaling WebSocket; remote track lands in a `<video>` element.

Reconnect uses a fixed backoff ladder `[1 s, 2 s, 4 s, 5 s]` on signaling
close/error or peer-connection failure. `AccessDeniedException` is treated
as **permanent** (IAM problem → operator action) and disables auto-retry.
`FpsBadge` measures real render FPS via `requestVideoFrameCallback()`.

**Topology** (`src/env/topology.ts`) maps env/role to AWS resources:

| Env | Role | Thing | KVS stream | Signaling channel |
|---|---|---|---|---|
| live | street | `nvr-live` | `demo-street-live` | `nvr-live-street-signaling` |
| live | booth | `nvr-live` | `demo-booth-bar-live` | `nvr-live-booth-signaling` |
| recorded | street | `nvr-recorded` | `demo-street-recorded` | `nvr-recorded-street-signaling` |
| recorded | booth | `nvr-recorded` | `demo-booth-bar-recorded` | `nvr-recorded-booth-signaling` |

Command topics follow `demo/<thing>/cmd/{narrate,rtsp_reload}`.

## 6. Video clock synchronization

Overlays must track **video time**, not wall-clock time, or a few seconds
of HLS/WebRTC latency desynchronizes boxes from pixels.

- `useVideoClockStore` holds `wallclockMs` + `mode` (`"live"` or
  `"synced"`). HLS players call `setFromFrag(programDateTime, fragStart,
  currentTime)` to derive the wall-clock instant of the frame being shown;
  WebRTC (sub-second) runs in `live` mode.
- `wireVideoClock()` (called once in `App`) subscribes to the clock and
  drives `tick()` on `useStreetEventsStore` and `useStreetAnalyticsStore`,
  so time-window aggregations follow the video position.
- Debug taps are exposed as `window.__videoClock__`,
  `window.__streetEvents__`, `window.__streetAnalytics__` for booth E2E
  checks from the browser console.

## 7. Mock mode

`VITE_MQTT_MODE=mock` (the default) swaps in `createMockMqttClient()` —
the full UI works offline: synthetic zone-dwell events, entrance
line-crossing alerts, street `result` payloads with person/car bboxes
(heatmap + counters light up), and a 5-step booth wine cycle roughly every
36 s alternating between full-flow and low-engagement outcomes. This is the
recommended mode for local development (`npm run dev`).

## 8. REST API surface

All calls go to `VITE_API_BASE_URL` (API Gateway):

| Endpoint | Used by |
|---|---|
| `GET /cameras`, `GET /cameras/{stream}/hls` | camera list, HLS clip sessions (booth modal replay) |
| `POST /street/narrative` | on-demand narrative trigger (publishes `demo/<thing>/cmd/narrate`) |
| `POST /api/zones/snapshot` / `suggest` / `apply` | admin zone recalibration (snapshot fetch → Claude vision suggestion → Greengrass deployment) |
| `GET /admin/cameras`, `PUT /admin/cameras/{name}/rtsp` | RTSP URL editor |
| `GET/PUT /admin/nvr/config`, `GET /admin/nvr/deployments` | Greengrass config + deployment status |
| `GET /admin/nvr-control`, `POST /admin/nvr-control/{reboot,deploy}` | EC2 NVR reboot / redeploy |

`/admin/*` routes require the Cognito User Pool session (SRP flow via
`amazon-cognito-identity-js` — no password ever crosses the wire). The
initial admin user is created with the command emitted as the
`DemoAdmin` stack output (see [INSTALL.md §4.4](./INSTALL.md#44-create-the-admin-user)).

## 9. Environment variables & build

From `dashboard/.env.example` (each value comes from a CDK stack output):

| Key | Required | Purpose |
|---|---|---|
| `VITE_AWS_REGION` | ✓ (default `ap-northeast-2`) | AWS region |
| `VITE_COGNITO_IDENTITY_POOL_ID` | ✓ (live) | guest identity for MQTT/KVS |
| `VITE_GUEST_ROLE_ARN` | ✓ (live) | classic-flow role for the WebRTC viewer |
| `VITE_IOT_ENDPOINT` | ✓ (live) | IoT Core Data-ATS endpoint |
| `VITE_API_BASE_URL` | ✓ | API Gateway base URL |
| `VITE_MQTT_MODE` | ✓ | `live` \| `mock` (default `mock`) |
| `VITE_ADMIN_USER_POOL_ID` / `VITE_ADMIN_USER_POOL_CLIENT_ID` | △ | `/admin` login |
| `VITE_NARRATIVE_ENABLED` / `VITE_HEATMAP_ENABLED` | × (default on) | feature toggles |

URL query parameters override env vars at runtime so the operator can flip
features without a rebuild: `?narrative=off`, `?heatmap=off` (and `=on` to
force-enable).

Scripts (`dashboard/package.json`):

```bash
npm run dev     # Vite dev server (mock mode works fully offline)
npm run lint    # tsc -b --noEmit
npm test        # vitest run
npm run build   # tsc -b && vite build → dist/
```

Deployment to S3 + CloudFront is done by
`infra/scripts/deploy-dashboard.sh`, which requires `DASHBOARD_BUCKET`,
`CF_DISTRIBUTION_ID`, and `CF_DOMAIN` in the environment — see
[INSTALL.md §4](./INSTALL.md#4-dashboard) for the full procedure and
[operations.md](./operations.md) for the runbook version.

## 10. Key files

- `dashboard/src/App.tsx` — routes + global mounts
- `dashboard/src/providers/MqttProvider.tsx` — topic routing hot path
- `dashboard/src/mqtt/topics.ts` — topic catalog + parsers
- `dashboard/src/mqtt/client.ts` — Cognito guest → SigV4 WSS → mqtt.js
- `dashboard/src/store/useBoothToastStore.ts` — cycle machine
- `dashboard/src/store/useZoneMetricsStore.ts` — 5-zone → 4-zone merge
- `dashboard/src/webrtc/useStreetWebrtcViewer.ts` — KVS WebRTC viewer
- `dashboard/src/env/topology.ts` — env/role → stream/channel mapping
- `dashboard/src/env.ts` — env resolver + URL overrides
