# Edge VLM NVR Demo — AWS Summit Seoul 2026 Booth

> ⚠️ **Demo / sample content — not production-ready.** This repository is a
> single-account booth/kiosk demonstration. Review and harden it before any
> real-world use. In particular:
>
> - **API auth:** the dashboard REST API (`/cameras/*`, `/street/narrative`,
>   `/vlm/*`, `/events`, `/counts`, `/alerts`) uses API Gateway **IAM (SigV4)**
>   authorization — the SPA signs requests with its Cognito **guest**
>   credentials, so anonymous callers cannot reach these paid-Bedrock /
>   analytics routes. `/admin` sits behind a Cognito user pool. For production,
>   move from a guest identity to **authenticated** identities and add AWS WAF
>   rate rules.
> - **Privacy / legal:** the pipeline detects and tracks **people** on camera
>   (YOLO + ByteTrack) and sends short video clips to a **third-party model**
>   (TwelveLabs Pegasus on Amazon Bedrock). This may constitute
>   location/activity tracking of individuals. Obtain the required
>   **privacy/legal review, notice, and consent** before deploying with real
>   camera feeds. The demo persists **zero attendee video** (RAM ring buffer,
>   1 h [Amazon Kinesis Video Streams](https://aws.amazon.com/ko/kinesis/video-streams/) retention, single overwritten `latest.jpg`) — keep that property.
> - **IAM / IoT:** demo IAM/IoT policies are scoped to the `demo/*` topic
>   namespace, `demo-*` / `nvr-*` / `com.demo.*` resource ARNs, and the single
>   account. Two items remain intentionally broad for the demo and should be
>   tightened before production reuse:
>   - **IoT provisioning permissions on the running role.** The NVR instance
>     role keeps `iot:CreateKeysAndCertificate` / `iot:CreatePolicy` /
>     `iot:AttachPolicy` on `Resource:"*"` because [AWS IoT Greengrass](https://docs.aws.amazon.com/greengrass/v2/developerguide/what-is-iot-greengrass.html) `--provision true`
>     generates cert/policy ARNs with random names not known at deploy time.
>     For production, move device provisioning to a one-time pre-provisioning
>     step (or a separate deploy-time role) and remove these create/attach
>     permissions from the long-running instance role.
>   - **S3 read scope.** The CCTV/NVR instance role reads pre-recorded assets
>     via a `arn:aws:s3:::demo-dashboard-*` wildcard, which could match other
>     buckets in the account. For production, scope this to the exact bucket
>     ARN (`demo-dashboard-{account}-{region}`) owned by the dashboard stack.

**What if a Network Video Recorder could explain what it sees, not just
record it?**

This repo is the complete, deployable demo shown at the AWS Summit Seoul 2026
booth. It turns ordinary CCTV/RTSP cameras into a live operations
copilot by pairing **edge computer vision** (YOLO11 + ByteTrack on AWS IoT
Greengrass) with **cloud vision-language models** (TwelveLabs Pegasus and
Anthropic Claude on Amazon Bedrock) — sending the VLM a few seconds of video
on meaningful events rather than a continuous stream, and persisting **zero
attendee video**.

## Architecture

![Vision AI architecture](docs/images/vision-ai-architecture.png)

## Why this architecture

VLM cost scales with cameras × call frequency, and most CCTV footage is
uneventful — so analyzing every frame with a video model spends the budget on
empty hallways. This demo splits the work differently: **the edge does the
watching, the VLM does the explaining**.

1. **The edge watches everything, the VLM sees only moments worth
   explaining.** Deterministic CV (YOLO11 tracking, zone geometry, dwell
   timers) runs 24/7 on the NVR with no per-frame cloud cost. VLM calls are
   event-gated: a slow periodic cadence plus triggers such as zone dwell,
   line-crossing bursts, or a bottle pickup — each carrying only a few
   seconds of video.
2. **The narration path runs through a metered gateway.** Street narratives
   flow through a single Lambda (`vlm_gateway`) that validates input, routes
   by task, remuxes the clip for **Pegasus**, and records every call — model,
   media seconds, estimated USD — to DynamoDB. The router also supports
   per-task model overrides via SSM and a one-step cascade to a stronger
   model. (The booth and zone-calibration Lambdas call Bedrock
   directly; each is IAM-scoped to exact model ARNs.)
3. **Zero persistence.** Video lives in a RAM ring buffer on the edge and a
   1-hour KVS retention window. Nothing attendee-shaped is ever written to
   disk.

## Demo scenarios

The dashboard serves the same pages in two flavors: `/live/*` (real PoE
cameras on an NVR) and `/recorded/*` (an EC2 "CCTV" replays mp4s over RTSP via
MediaMTX, so the **full edge pipeline runs identically with no camera
hardware** — this is how the demo stays reproducible).

### 1. Street analytics — "is anyone waiting without staff attention?"

`/live/street` · `/recorded/street`

![Street analytics](docs/images/scenario-street.png)

A ceiling camera watches the walkway in front of the booth. On the edge,
YOLO11 + ByteTrack tracks every passer-by, and a **5-zone model** turns raw
tracks into retail funnel telemetry:

- `zone_aware` (far band — passing traffic) → `zone_approach_left/right`
  (flanking inbound paths) → `zone_engage` (booth front) — plus `zone_staff`
  (the staff counter), so the system knows the difference between *a customer
  waiting* and *a customer being served*
- every 5 s the edge publishes zone metrics over MQTT: occupancy, per-zone
  dwell (including still-in-progress dwells), left/right line crossings,
  engagement rate, and a de-duplicated 60 s peak-concurrency figure
- the video itself arrives over **KVS WebRTC in well under a second**, with
  zone polygons and track boxes baked into the pixels on the edge — what you
  see is exactly what the model sees

On a 15-second cadence — or immediately when a zone-dwell or line-burst
trigger fires — the edge slices the last 5 seconds of fragmented MP4 from its
RAM ring buffer and invokes the narrator Lambda. The VLM gateway remuxes the
clip, sends it to **Pegasus**, and publishes a Korean operational narrative —
*"응대권에 손님 1명이 기다리는데 직원이 보이지 않음 — 응대 공백"* — along
with the model latency, while metering the call (model, media seconds,
estimated USD) into DynamoDB. A service-gap alarm fires when guests linger in
the engage zone with no staff visible.

### 2. Booth wine agent — from bottle pickup to staff briefing

`/live/booth` · `/recorded/booth`

![Booth wine agent](docs/images/scenario-booth.png)

A bar camera watches a wine display. The `wine.select` edge component tracks
bottle bounding boxes by IoU and calls a pickup when a bottle's center moves
≥30 px over two consecutive inferences — which opens an **interaction cycle**
with a 1 Hz engagement heartbeat.

Ten seconds after the pickup, the edge slices a `[T-5, T+5]` clip from its
ring buffer and invokes the `booth_wine_agent` Lambda, which sends the clip
to **Pegasus** with a prompt that knows the four wines on display. In a
single call the model identifies *which* bottle was handled and writes a
staff briefing — situation, customer behavior, engagement level, suggested
approach, urgency. The result lands in DynamoDB and streams to the dashboard
as a toast that expands into a modal: clip replay on the left, wine detail in
the middle, agent analysis and timeline on the right. When the visitor walks
away (5 s of no motion), the cycle closes itself.

### 3. Admin console — NVR fleet control + AI zone recalibration

`/admin` (Cognito login)

The operations side of the demo:

- **NVR control** — start/stop the live and recorded NVR EC2 hosts, watch
  Greengrass deployment status per device
- **Camera config** — edit RTSP URLs; changes ship as a Greengrass
  `configurationUpdate` and the edge components hot-reload their streams
- **AI zone recalibration** — the highlight: the edge uploads one clean
  pre-overlay frame to S3 every 5 minutes; pressing *Recalibrate* sends that
  frame to **Claude vision**, which proposes fresh 5-zone polygons for the
  current camera angle. You preview the suggested zones over the snapshot,
  hit apply, and a new deployment pushes them to the edge — no more editing
  polygon JSON by hand when someone bumps the camera

### 4. Reference deck — the booth's idle loop

`/reference`

A self-running 13-slide presentation (architecture, data flow, zone model,
KVS internals, cost design) rendered by the dashboard itself — the screen the
booth showed between live demos.

## How a narrative is born (end to end)

```
RTSP → YOLO11+ByteTrack (edge, 24/7, no per-frame cloud cost)
     → zone state machine → MQTT zone metrics (every 5 s, always)
     → "worth explaining?" — zone dwell · line burst · 15 s heartbeat
                                    │
                                    ▼
     RAM ring buffer slice (5 s fMP4) → demo-street-narrator (shim, serialized)
     → vlm_gateway: validate → route(task,input) → remux → Pegasus invoke
       → normalize → cost record (DynamoDB demo-vlm-usage)
     → IoT publish demo/{thing}/street/narrative (+ model, latency, est. USD)
     → dashboard insight feed
```

Failure never silences the dashboard: any error in that chain degrades to a
fallback narrative with a `degraded_reason` instead of dropping the message.

## Repository layout

```
├── greengrass/components/          # Edge (Greengrass v2), all at 1.0.0
│   ├── com.demo.nvr.street.analyze/   # YOLO+ByteTrack, 5-zone metrics, WebRTC
│   │                                  #  MASTER, ring buffer, S3 snapshot
│   ├── com.demo.wine.select/          # bottle-pickup detection → Lambda invoke
│   └── com.demo.nvr.kvs.producer/     # GStreamer kvssink → KVS streams
├── cloud/
│   ├── lambdas/                    # 11 Lambdas (vlm_gateway, booth_wine_agent,
│   │                               #  narrators, admin, zones_calibrator, …)
│   ├── layers/vlm_shared/          # shared DTOs/parsers/prompts (+ PBT tests)
│   └── tools/                      # e2e / benchmark / demo-runner scripts
├── dashboard/                      # React 19 + Vite SPA (MQTT over WSS, WebRTC)
├── media/prerecorded/              # your own footage for /recorded/* (not included)
├── infra/                          # AWS CDK (Python) — 12 stacks
│   ├── stacks/                     # network, storage, kvs, iot, admin, booth,
│   │                               #  functions, dashboard, nvr, nvr_live/recorded
│   ├── scripts/                    # register-nvr.sh, deploy-dashboard.sh, …
│   └── layers/ffmpeg/              # static ffmpeg layer (built via Makefile)
├── sample/                         # KVS streaming client for test footage
└── docs/                           # INSTALL, architecture/edge/cloud/dashboard,
                                    #  operations runbook, constraints, ADRs
```

## Getting started

Full step-by-step (every stack, script, and env var explained):
**[docs/INSTALL.md](docs/INSTALL.md)**. The short version:

```bash
make -C infra/layers/ffmpeg                      # ffmpeg Lambda layer (once)
cd infra && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && npx aws-cdk@latest bootstrap
npx aws-cdk@latest deploy DemoNetwork DemoStorage DemoAlert \
    DemoKvs DemoIot DemoAdmin DemoBooth DemoFunctions \
    DemoDashboard DemoNvr --require-approval never
npx aws-cdk@latest deploy DemoNvrRecorded   # optional: camera-free edge
```

Then configure and ship the dashboard ([INSTALL §4](docs/INSTALL.md#4-dashboard)).

## Tests

Each Lambda and edge component is a self-contained package. The root
`Makefile` wraps every suite:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

make test            # cloud lambdas + shared layer + edge components + infra
make test-dashboard  # vitest (needs: cd dashboard && npm ci)
```

CI (`.github/workflows/ci.yml`) runs the same targets plus the dashboard build
on every push/PR.

## Cost & security posture

- **Cost**: VLM calls are event-gated, so Pegasus sees a few seconds of
  video per trigger rather than a stream. Every gateway-routed call is
  metered into `demo-vlm-usage` (model, media seconds, estimated USD), a
  stream aggregator publishes running totals over MQTT, and CloudWatch
  alarms watch gateway invocation rate and errors. The booth and
  zone Lambdas call Bedrock directly and are tracked via CloudWatch rather
  than the usage table.
- **IAM**: Bedrock permissions are scoped to exact model/inference-profile
  ARNs; the street narrator shim has no Bedrock permissions at all — it can
  only invoke the gateway. The browser runs as a Cognito **guest**
  (unauthenticated) identity whose MQTT access is scoped to the `demo/*`
  namespace: it may **subscribe/receive on `demo/*` and publish only the booth
  trigger under `demo/*`** (it cannot publish to arbitrary topics). The guest
  also holds `iot:AttachPrincipalPolicy` on `*` — this is unavoidable because
  the legacy v1 IoT API authorizes on the Cognito identity id, not an IoT ARN,
  so it cannot be resource-scoped (see `dashboard_stack.py`). `/admin` sits
  behind a Cognito user pool (SRP), and the public REST routes require a signed
  (SigV4, guest-credential) `execute-api` call — see the "API auth" note at
  the top. Two IAM items remain scoped for demo use and
  should be tightened for production — see the "IAM / IoT" hardening note at
  the top: the NVR instance role's IoT create/attach-policy permissions
  (move to pre-provisioning) and its `demo-dashboard-*` S3 read wildcard
  (scope to the exact bucket ARN).
- **Privacy**: no attendee video is persisted — RAM ring buffers on the edge,
  1 h KVS retention, snapshots overwrite a single `latest.jpg` per camera.

## License

MIT-0 — see [LICENSE](LICENSE). Third-party dependency licenses are listed in
[NOTICE](NOTICE); note that the edge components depend on **`ultralytics`
(YOLO11), which is AGPL-3.0** — it is not redistributed here, but review its
terms before reusing this sample.

This is sample code, for non-production usage. You should work with your
security and legal teams to meet your organizational security, regulatory and
compliance requirements before deployment. In particular, review IAM policies,
retention, and the privacy considerations described at the top of this README.
