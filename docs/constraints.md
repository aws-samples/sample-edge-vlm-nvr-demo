# Design Constraints & Glossary

Four project-wide constraints govern every design decision in this demo. Code
comments reference them by code (`C-01` … `C-04`), so **the numbering is
stable** — do not renumber. A parallel `SECURITY-xx` series covers security
rules, also referenced from code.

---

## C-01: Zero Persistence

**Video data must never be written to durable storage, in any form.**

Allowed:

- RAM buffering on the edge (ring buffers in `street.analyze` / `wine.select`)
- Transient retention inside KVS — every stream is created with
  `DataRetentionInHours=1`, the minimum (enforced by an infra test)
- In-memory buffers inside Lambdas (`del` immediately after use)
- Ephemeral Lambda `/tmp` scratch files during ffmpeg remux, deleted in a
  `finally` block

Prohibited:

- Writing video/clips to S3, EBS, EFS, or the edge device's local disk
- Enabling any KVS S3 sink/export path
- Archiving source video in any form beyond inference results

Boundary case: the edge uploads **one raw still frame** per camera to
`s3://…/snapshots/{thing}/latest.jpg` (overwritten in place) to power the
admin zone-recalibration flow. A single overwritten frame is deliberate and
documented; video is not.

## C-02: AWS-First

**This is an AWS Summit demo — use an AWS service for every component where
one exists.**

| Service | Used for |
|---------|----------|
| IoT Greengrass v2 | edge component deployment & lifecycle |
| Kinesis Video Streams | video transport (PutMedia, WebRTC signaling) |
| Amazon Bedrock | all model inference — TwelveLabs Pegasus 1.2 (video) and Anthropic Claude (text/vision) via `invoke_model` |
| Lambda | all serverless compute (VLM gateway, agents, admin, REST) |
| IoT Core (MQTT) | edge-cloud events + dashboard realtime feed |
| DynamoDB | events, zone metrics, VLM usage/cost records |
| SNS | alert fan-out |
| S3 + CloudFront, Cognito, API Gateway | dashboard hosting, auth, REST |

Pegasus 1.2 is the one non-AWS-authored model in the stack, and even it is
consumed through Bedrock — no third-party endpoints are called.

## C-03: Unstable-Network Tolerance

**Venue internet can degrade or drop. Edge inference must keep working, and
recovery must be graceful.**

| Layer | Behavior when the uplink fails |
|-------|--------------------------------|
| Camera to NVR (LAN) | RTSP over local wired PoE LAN — internet-independent |
| Edge ML | YOLO + ByteTrack + zone metrics run fully locally; models are pre-deployed by Greengrass |
| Edge to cloud | Lambda invokes fail fast (no retries) and drop the trigger — the next 15 s narrative heartbeat regenerates state rather than replaying a backlog |
| Dashboard | MQTT client auto-reconnects (5 s period) and surfaces `connecting / connected / disconnected`; a mock-data mode exists but live mode never silently falls back to it |

## C-04: Demo Stability

**A live demo must not fail. Stability beats feature richness.**

- **Never silent**: any failure in the VLM pipeline degrades to a fallback
  narrative carrying a `degraded_reason` instead of dropping the message
  (gateway global error handler + narrator shim safety net).
- **Serialized VLM calls**: the narrator entry point runs with reserved
  concurrency 1, so Pegasus sees at most one video call at a time.
- **Recorded environment**: `/recorded/*` replays MP4s over RTSP (MediaMTX on
  EC2) through the *identical* edge pipeline — controlled input, zero camera
  hardware, and a ready fallback if live cameras misbehave.
- **Manual triggers**: the wine scenario accepts a manual trigger — no
  waiting for chance events on stage.
- **Mock data toggle**: the dashboard can switch to mock MQTT data for
  rehearsals.

## Security rules (SECURITY-xx)

| Code | Rule | Enforced in |
|------|------|-------------|
| SECURITY-01 | New DynamoDB tables use explicit encryption (AWS-managed KMS) | `infra/stacks/storage_stack.py` |
| SECURITY-05 | The VLM gateway validates every request: `task` / `input_kind` allowlist, base64 validity, payload size caps, identifier sanitization | `cloud/lambdas/vlm_gateway/handler.py`, `cloud/layers/vlm_shared` |
| SECURITY-06 | IAM policies are scoped to exact function/model ARNs — `Resource: '*'` is banned for invoke permissions | `infra/stacks/functions_stack.py` |

Higher numbers in the series (e.g. SECURITY-10 single shared remux
implementation, SECURITY-15 fail-fast Bedrock client) cover code-hygiene
rules; see the code comments where they appear.

## Glossary

| Term | Definition |
|------|------------|
| **NVR** | Network Video Recorder — here, the Linux edge host running Greengrass that ingests camera RTSP and runs ML locally |
| **thing / role** | IoT thing name of an NVR (`nvr-live`, `nvr-recorded`) / pipeline role on that thing (`street`, `booth`) |
| **live / recorded** | The two parallel environments: real PoE cameras vs. MP4s replayed over RTSP — same edge pipeline either way |
| **PoE** | Power over Ethernet — one cable carries both power and data to a camera |
| **KVS** | Amazon Kinesis Video Streams — video transport (ingest, archived-media reads, WebRTC signaling) |
| **PutMedia / GetMedia** | KVS ingest API / KVS read APIs returning MKV (incl. `GetMediaForFragmentList` for archived fragments) |
| **WebRTC MASTER** | The edge-side peer (aiortc) that serves annotated live video to the dashboard with sub-second latency |
| **VLM** | Vision Language Model — a model that turns image/video input into text analysis |
| **Pegasus** | TwelveLabs Pegasus 1.2, the video-native VLM, invoked through Bedrock |
| **YOLO / ByteTrack** | Real-time object detector (YOLO11) / multi-object tracker keeping stable track IDs across frames |
| **zone** | A virtual polygon over the camera frame. The street model has five: `zone_aware` (far band, passing traffic), `zone_approach_left` / `zone_approach_right` (inbound flanks), `zone_engage` (booth front), `zone_staff` (staff counter) |
| **dwell** | Continuous time a track spends inside a zone; metrics report completed and still-active dwells |
| **engagement rate** | Share of aware-zone traffic that entered an approach zone within the rolling 60 s window — the funnel conversion metric |
| **funnel** | Passing traffic -> approach -> engage progression rendered from zone metrics |
| **line crossing** | A track crossing the configured counting line; a burst of them is a trigger |
| **ring buffer** | RAM-only rolling video buffer on the edge from which 10 s clips (`[T-5, T+5]`) are sliced — never touches disk |
| **trigger** | Reason a clip is analyzed: `zone_dwell` (>= 10 s in-zone), `line_burst` (>= 5 crossings), periodic heartbeat (15 s), or `manual` |
| **narrative** | The operational summary a VLM produces for a clip, published to `demo/{thing}/{role}/narrative` with model, latency, and cost |
| **cycle** | A booth wine interaction: bottle pickup opens it, a 1 Hz engagement heartbeat sustains it, ~5 s without motion closes it (`cycle_end`) |
| **cascade** | The gateway's one-shot escalation of a low-confidence answer to a stronger model — at most once per request |
| **degraded** | Fallback result carrying `degraded_reason` when analysis fails — the C-04 "never silent" mechanism |
| **Zero Persistence** | The C-01 policy: no video ever written to durable storage |
| **false positive** | An event flagged by detection that did not actually happen — why stage demos favor manual triggers (C-04) |
| **zone recalibration** | Admin flow where Claude vision proposes fresh zone polygons from the latest snapshot frame, shipped to the edge as a `configurationUpdate` |
