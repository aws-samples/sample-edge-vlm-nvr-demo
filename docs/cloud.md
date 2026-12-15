# Cloud Layer — AWS Infrastructure

Region: `ap-northeast-2`, account placeholder `<AWS_ACCOUNT_ID>`. All infrastructure is defined with CDK v2 in Python under `infra/`.

## 1. Stack Topology

```
DemoNetwork         (VPC + security groups)
    |
DemoStorage         (DynamoDB tables x5)
DemoAlert           (SNS topics x3)
DemoKvs             (KVS streams x4 + WebRTC signaling channels x7)
DemoIot             (IoT Thing + policy)
DemoAdmin           (Cognito User Pool)
    |
DemoBooth           (booth wine agent Lambda + ffmpeg layer)
    |
DemoFunctions       (core Lambdas + API Gateway + alarms)
    |
DemoDashboard       (CloudFront + S3 + Cognito Identity Pool)
    |
DemoNvr             (S3 artifacts + Thing Group + TES role + CodeBuild)
    |
DemoNvrLive         (EC2, live RTSP)
DemoNvrRecorded     (EC2 x3: CCTV x2 + NVR x1, pre-recorded loops)
```

Registration order in `infra/app.py`: Network → {Storage, Alert, Kvs, Iot, Admin} → Booth (takes the `booth_interactions` table) → Functions (takes tables, topics, `vlm_usage`, Cognito pool; explicit dependency on Admin) → Dashboard (takes the API URL) → Nvr → {NvrLive, NvrRecorded} (depend on Nvr + Network).

## 2. Lambda Inventory

Eleven functions live under `cloud/lambdas/`:

| Function | Source dir | Trigger | Responsibility |
| --- | --- | --- | --- |
| `demo-vlm-gateway` | `vlm_gateway` | Direct invoke (from shim) + API GW `POST /vlm/analyze` | Single gate for all VLM calls: validate → route → invoke → normalize → cascade → cost → emit |
| `demo-vlm-cost-aggregator` | `vlm_cost_aggregator` | DynamoDB Stream (`demo-vlm-usage`, batch 25, retry 2) | Aggregates per-thing cost deltas, publishes `demo/{thing}/street/model_cost` |
| `demo-street-narrator` | `street_narrator` | Edge direct invoke + API GW `POST /street/narrative` | Thin shim: relays edge clips to the gateway; degraded fallback publisher |
| `demo-booth-wine-agent` | `booth_wine_agent` | Edge direct invoke (`clip_b64` payload) | 5-step wine interaction agent (Pegasus analysis, guide card, staff alert) |
| `demo-zones-calibrator` | `zones_calibrator` | API GW `POST /api/zones/{suggest,apply,snapshot}` (Cognito) | Claude vision zone suggestions + Greengrass deployment of zone config |
| `demo-alert-handler` | `alert_handler` | DynamoDB Stream (`demo-events`, batch 5, retry 2) | Maps `event_type` to SNS topic, copies into `demo-alerts` |
| `demo-dashboard-push` | `dashboard_push` | DynamoDB Stream (`demo-alerts`, batch 5, retry 2) | Publishes alert INSERTs to `demo/alert/{alert_type}` over MQTT |
| `demo-rest-api` | `rest_api` | API GW proxy fallback (`/{proxy+}`) | Read-only queries: `/events`, `/counts`, `/alerts` |
| `demo-cameras-api` | `cameras` | API GW `GET /cameras`, `GET /cameras/{stream_name}/hls` | KVS stream listing + HLS URL issuance |
| `demo-admin-api` | `admin` | API GW `/admin/nvr*` (Cognito) | NVR control plane: Greengrass deployments, presets, EC2 reboot |
| `demo-admin-cameras-api` | `admin_cameras` | API GW `/admin/cameras*` (Cognito) | RTSP URL CRUD in SSM + IoT change notification |

### 2.1 demo-vlm-gateway

Memory 1024 MB, timeout 30 s, layers `demo-vlm-shared` (parsers, DTOs, prompts, media remux from `cloud/layers/vlm_shared/`) and the static ffmpeg layer (`FFMPEG_BIN=/opt/bin/ffmpeg`). Env: `USAGE_TABLE` (`demo-vlm-usage`). Pipeline detail in section 3.

### 2.2 demo-street-narrator (shim)

The narrator is a single `handler.py`. Historically it called Pegasus directly; now every VLM call goes through the gateway, and this function only remains as the stable entry point the edge invokes by name (no edge redeploy needed).

- **Direct invoke path** (payload has `clip_b64`): forwards `{thing, role, task: "street_insight", input_kind: "video", trigger, t0, t1, request_id, clip_b64}` to `GATEWAY_FUNCTION_NAME` (env, default `demo-vlm-gateway`) synchronously (`RequestResponse`) and relays the response. Its Lambda client uses `read_timeout=40`, `retries=0`; the shim's own timeout is 35 s so the synchronous delegation outlives the gateway's 30 s timeout.
- **Failure path**: if the gateway invoke errors, the shim itself publishes a degraded narrative (`scene_label: "unknown"`, `model: "none"`, `degraded_reason`) to `demo/{thing}/{role}/narrative` — the dashboard must never go silent (C-04).
- **API Gateway path** (`POST /street/narrative` with `{thing}`): publishes a manual-trigger command to `demo/{thing}/cmd/narrate` and returns `202 Accepted`.
- `reserved_concurrent_executions=1`: Pegasus rejects concurrent calls (empirically ~70% failure at 2 concurrent). Serializing the shim while it blocks on the gateway guarantees at most one video → Pegasus call in flight.

### 2.3 demo-booth-wine-agent

Memory 3072 MB, timeout 60 s, ffmpeg layer, env `INTERACTIONS_TABLE_NAME`. Five-step flow: `detect` (cycle dedupe via conditional put — first writer wins) → `observe` (`still_moving` heartbeat evaluation) → `fetch_clip` (`clip_b64` from the edge ring buffer; KVS `GetMedia` remains as a legacy fallback when absent) → `analyze` (Pegasus, six-field JSON) → `notify`. Publishes `demo/{thing}/booth/agent_timeline` (step trace), `demo/{thing}/booth/guide_card` (visitor-facing card), and `demo/{thing}/booth/staff_notification` (only when confidence >= 0.3, `BOOTH_LOW_CONFIDENCE_THRESHOLD`). Interaction rows go to `demo-booth-interactions` with a 30-day TTL; cycle-claim rows reuse the same partition key space (`interaction_id = cycle_id`) with a short TTL (`BOOTH_CYCLE_TTL_SECONDS`, default 30 s). Pegasus failure publishes a fallback payload (`confidence=0.0`) instead of nothing.

### 2.4 demo-zones-calibrator

Runtime Python 3.11, 512 MB, env `THING_GROUP_ARN` and `SNAPSHOT_BUCKET` (the artifacts bucket). This function deliberately does **not** go through the VLM gateway — it calls Claude directly via `bedrock_vision.py` (`CLAUDE_MODEL_ID = global.anthropic.claude-sonnet-4-6`):

- `POST /api/zones/snapshot` `{thing}` → returns the latest edge-uploaded frame from `s3://{SNAPSHOT_BUCKET}/snapshots/{thing}/latest.jpg` as `image_b64`; 404 `NO_SNAPSHOT` if the edge has not uploaded yet.
- `POST /api/zones/suggest` `{image_b64, prompt?}` → Claude vision returns zone polygons. The optional operator hint is appended to the base prompt (capped at 500 characters). Responses must contain `zone_aware`, `zone_approach`, `zone_engage`, and `line_pass`; unparseable model output returns 502 `BAD_AI_RESPONSE` with the raw response head for debugging.
- `POST /api/zones/apply` `{zones, line_pass}` → validates (polygons >= 3 points, line = 2 points) and creates a Greengrass deployment against `THING_GROUP_ARN` with the zone JSON as a `configurationUpdate.merge`; returns `{deploymentId, iotJobId}`.

### 2.5 demo-cameras-api

`STREAM_PREFIX=demo-` (umbrella prefix for all demo KVS streams) and `HLS_EXPIRES_IN_SECONDS=3600`. The 1-hour session TTL matches the dashboard player's 55-minute re-issue cadence — shorter TTLs caused hls.js to hammer KVS with `400 ClientLimitExceeded` loops once a playlist refresh fell past token expiry.

### 2.6 demo-admin-api / demo-admin-cameras-api

`demo-admin-api` (env `THING_GROUP_NAME`, `EVENTS_TABLE_NAME`, `COUNTS_TABLE_NAME`) serves NVR config, deployment listing/detail, presets, event/count statistics, NVR instance status, EC2 reboot, and Greengrass redeploy. `demo-admin-cameras-api` stores RTSP URLs in SSM under `/demo/nvr/live/rtsp/{camera_id}` and `/demo/nvr/recorded/rtsp/{camera_id}` and notifies devices by publishing to `demo/nvr/*` topics.

## 3. VLM Gateway Pipeline

`demo-vlm-gateway` is the single gate for all model calls on the street narrative path. Per request:

```
parse -> validate -> route -> invoke -> normalize -> cascade(max 1) -> cost -> emit
```

Any stage throwing an exception is caught by a global error handler that produces a degraded result (fallback DTO + `degraded_reason`) rather than silence.

**Parse.** Accepts either a direct-invoke event or an API Gateway request (`body` present → synchronous mode). `AnalyzeRequest.from_event` infers `input_kind` from the payload (`clip_b64` → `video`, otherwise `image`) and defaults `task` to `street_insight`. The edge payload contract (`{thing, role, trigger, t0, t1, clip_b64, request_id, meta}`) passes through unchanged.

**Validate (SECURITY-05, fail-closed).** Rejects with 400 before any model call: unknown `task` (allowed: `street_insight`, `zone_suggest`, `safety`) or `input_kind` (`image`, `video`); `thing` must be alphanumeric plus `-_`, max 128 chars; `image_b64` capped at 8 MiB and `clip_b64` at 7 MiB of base64 (Lambda payload margin); both must decode as strict base64.

**Route.** The policy table maps `(task, input_kind)` to a provider:

| Task | Input | Provider / model |
| --- | --- | --- |
| `street_insight` | `video` | Pegasus `twelvelabs.pegasus-1-2-v1:0` |
| `zone_suggest` | `image` | Claude Sonnet `global.anthropic.claude-sonnet-4-6` |
| `safety` | `video` | Pegasus `twelvelabs.pegasus-1-2-v1:0` |

A per-thing/per-task operator override is read from SSM (`/demo/vlm/override/{thing}/{task}`, value = provider name) and wins when that provider supports the input kind; otherwise policy applies. Lookup failures fall back silently to policy. `VLM_OVERRIDE_DISABLED=1` disables overrides entirely.

**Invoke.** Adapters format provider-specific bodies. The Pegasus body is strictly `inputPrompt` + `mediaSource` — adding sampling parameters causes `ValidationException` on some fragmented MP4s. Video inputs are remuxed to a clean MP4 (`vlm_shared.media.remux_to_mp4`, ffmpeg layer) before invocation; remux failure falls back to the raw clip. Claude uses the Anthropic Messages format with the image block before the text block.

**Normalize.** `vlm_shared.parsers.normalize(task, text)` converts raw model text into a typed DTO (`StreetInsight` or `ZoneSuggestion`) and returns a `degraded_reason` when parsing had to fall back.

**Cascade (max 1 escalation).** If the first pass is degraded or low-confidence (`scene_label`/`service_state` of `unknown`, or an anomaly with `warn`/`danger` severity), the cascade table nominates a second model — Claude Haiku `apac.anthropic.claude-haiku-4-5-20251001-v1:0` for `street_insight`/`safety`. A first-pass Claude result never cascades. Because the second pass is image-input, it runs **only when the request carried a keyframe `image_b64`** alongside the clip; without one, the first result stands. If the second pass parses cleanly it is adopted; billable units and latency accumulate across both passes.

**Cost.** `cost_meter.estimate` prices the call from a static rate table (USD): Pegasus `per_second=0.00049` + `per_1k_out=0.0075`; Claude Sonnet 4.6 `per_1k_in=0.003` / `per_1k_out=0.015`; Claude Haiku 4.5 `per_1k_in=0.001` / `per_1k_out=0.005`. Models without a rate return `usd=None` and are marked unestimated. Each call writes one item to `demo-vlm-usage` (metadata only — no image or video bytes, C-01) with a 30-day TTL; a write failure logs but never blocks the analysis.

**Emit.** Direct-invoke requests publish the normalized DTO plus `model`, `model_latency_ms`, `usd_estimated`, `cascaded`, and any `degraded_reason` to `demo/{thing}/{role}/narrative`. API Gateway requests get the same body as a synchronous 200 response instead.

Downstream, `demo-vlm-cost-aggregator` consumes the `demo-vlm-usage` stream, sums per-thing deltas per batch (`delta_calls`, `delta_usd_estimated`, `delta_cascaded`, `by_model`), and publishes them to `demo/{thing}/street/model_cost` for the dashboard's cost panel.

## 4. Storage

### 4.1 DynamoDB Tables (DemoStorage)

| Table | PK | SK | TTL | Stream | Purpose |
| --- | --- | --- | --- | --- | --- |
| `demo-events` | `camera_id` | `timestamp` | - | NEW_AND_OLD_IMAGES | Event log (`zone_dwell`, `night_intrusion`, ...) — feeds `demo-alert-handler` |
| `demo-counts` | `line_id` | `timestamp` | - | NEW_AND_OLD_IMAGES | Line-crossing counts (time-series stand-in — Timestream is unavailable in this region) |
| `demo-alerts` | `alert_type` | `timestamp` | - | NEW_AND_OLD_IMAGES | Alert history — feeds `demo-dashboard-push` |
| `demo-booth-interactions` | `interaction_id` | - | `ttl` | - | Wine interaction log + cycle dedupe (cycle rows use `cycle_id` as the PK value) |
| `demo-vlm-usage` | `request_id` | `ts` | `ttl` | NEW_IMAGE | Per-call VLM usage/cost records (metadata only); AWS-managed KMS encryption; stream feeds the cost aggregator |

All tables are `PAY_PER_REQUEST`.

### 4.2 S3 Buckets

| Bucket | Purpose | Access |
| --- | --- | --- |
| `demo-nvr-artifacts-{account}-{region}` | Greengrass component artifacts, recipes, bootstrap script, CodeBuild source/output, edge snapshots | TES role read; edge write restricted to `snapshots/*`; CodeBuild read/write |
| `demo-dashboard-{account}-{region}` | Dashboard SPA static files + pre-recorded demo MP4s (`assets/prerecorded/`) | CloudFront OAC |

Artifacts bucket layout:

```
s3://demo-nvr-artifacts-{account}-{region}/
  com.demo.nvr.kvs.producer/1.0.0/      # component payloads (.py, .so, .tar.gz)
  com.demo.nvr.street.analyze/1.0.0/
  com.demo.wine.select/1.0.0/
  recipes/com.demo.nvr.kvs.producer/1.0.0.yaml
  recipes/com.demo.nvr.street.analyze/1.0.0.yaml
  recipes/com.demo.wine.select/1.0.0.yaml
  scripts/register-nvr.sh
  codebuild/buildspec.yml
  snapshots/{thing}/latest.jpg          # edge raw-frame snapshots
```

C-01 compliance: no operational video is ever written to S3. The MP4s under `assets/prerecorded/` are pre-produced demo sources, and Lambda paths that touch video hold it in memory only, releasing buffers after model calls.

## 5. API Gateway

One REST API (`demo-dashboard-api`) with CORS enabled. Explicit routes are registered before the catch-all proxy so it cannot swallow them:

| Route | Method | Auth | Backend |
| --- | --- | --- | --- |
| `/cameras`, `/cameras/{stream_name}/hls` | GET | public | `demo-cameras-api` |
| `/street/narrative` | POST | public | `demo-street-narrator` (MQTT command fan-out, 202) |
| `/vlm/analyze` | POST | public | `demo-vlm-gateway` (synchronous) |
| `/api/zones/suggest`, `/api/zones/apply`, `/api/zones/snapshot` | POST | Cognito | `demo-zones-calibrator` |
| `/admin/nvr/config` (GET/PUT), `/admin/nvr/deployments`, `/admin/nvr/deployment/{deploymentId}`, `/admin/nvr/presets`, `/admin/nvr/presets/{name}/apply` (POST), `/admin/nvr/events/counts` | mixed | Cognito | `demo-admin-api` |
| `/admin/nvr-control` (GET), `/admin/nvr-control/reboot` (POST), `/admin/nvr-control/deploy` (POST) | mixed | Cognito | `demo-admin-api` |
| `/admin/cameras` (GET), `/admin/cameras/{name}/rtsp` (PUT) | mixed | Cognito | `demo-admin-cameras-api` |
| `/{proxy+}` | ANY | public | `demo-rest-api` (`/events`, `/counts`, `/alerts`) |

Admin routes use a Cognito User Pools authorizer bound to the `DemoAdmin` user pool.

## 6. Messaging

### 6.1 IoT Core MQTT Topics (cloud-side)

| Topic | Publisher | Consumer | Payload highlights |
| --- | --- | --- | --- |
| `demo/{thing}/{role}/narrative` | `demo-vlm-gateway` (normal), `demo-street-narrator` (degraded fallback) | Dashboard | `scene_label`, `engagement_level`, `service_state`, `visitor_count_est`, `staff_visible`, `summary`, `recommendation`, `highlight`, `anomaly`, `model`, `usd_estimated`, `cascaded`, `degraded_reason?` |
| `demo/{thing}/cmd/narrate` | `demo-street-narrator` (API GW path) | Edge `street.analyze` | `{request_id, trigger: "manual"}` |
| `demo/{thing}/street/model_cost` | `demo-vlm-cost-aggregator` | Dashboard | `delta_calls`, `delta_usd_estimated`, `delta_cascaded`, `by_model` |
| `demo/{thing}/booth/agent_timeline` | `demo-booth-wine-agent` | Dashboard | 5-step trace `{events: [{tool, at_ms, result}]}` |
| `demo/{thing}/booth/guide_card` | `demo-booth-wine-agent` | Dashboard | visitor-facing card + `clip_start`/`clip_end` |
| `demo/{thing}/booth/staff_notification` | `demo-booth-wine-agent` | Dashboard staff tab | only when confidence >= 0.3 |
| `demo/alert/{alert_type}` | `demo-dashboard-push` | Dashboard | alert row from the `demo-alerts` stream |

`{thing}` is `nvr-live` or `nvr-recorded`. Edge-published topics (`demo/{thing}/street/result`, `demo/{thing}/street/zone_metrics`, `demo/{thing}/booth/*`) are documented in [./edge.md](./edge.md). There are no IoT Rules in the CDK app — the edge invokes Lambdas directly with TES credentials; the KVS `GetMedia` path in the wine agent remains only as a legacy fallback.

### 6.2 SNS Topics (DemoAlert)

| Topic | Fed by | Purpose |
| --- | --- | --- |
| `demo-staff-alert` | `demo-alert-handler` (`event_type=zone_dwell`) | Unattended-visitor staff alert |
| `demo-security-alert` | `demo-alert-handler` (`event_type=night_intrusion`) | Security alert |
| `demo-safety-alert` | (reserved — no mapping in the current handler) | Safety alert channel |

Subscriptions are not defined in CDK; they are attached manually per venue.

### 6.3 CloudWatch Alarms

| Alarm | Metric | Threshold |
| --- | --- | --- |
| `demo-street-narrator-high-invocations` | invocations, 30 min sum | > 600 (runaway-loop guard) |
| `demo-street-narrator-errors` | errors, 5 min sum | > 5 |
| `demo-vlm-gateway-high-invocations` | invocations, 30 min sum | > 600 (cost-ceiling visibility — the gateway runs on-demand concurrency) |
| `demo-vlm-gateway-errors` | errors, 5 min sum | > 5 |

## 7. IAM Design

### 7.1 Model-ARN Scoping (SECURITY-06)

Bedrock permissions on the VLM path are scoped to explicit model and inference-profile ARNs — never `Resource: "*"`. The gateway role allows `bedrock:InvokeModel` on exactly:

```
arn:aws:bedrock:{region}::foundation-model/twelvelabs.pegasus-1-2-v1:0
arn:aws:bedrock:{region}::foundation-model/anthropic.claude-sonnet-4-6*
arn:aws:bedrock:{region}:{account}:inference-profile/global.anthropic.claude-sonnet-4-6
arn:aws:bedrock:{region}::foundation-model/apac.anthropic.claude-haiku-4-5-*
arn:aws:bedrock:{region}:{account}:inference-profile/apac.anthropic.claude-haiku-4-5-*
```

Claude Sonnet 4.6 is only reachable through the global cross-region inference profile; roles using it (`demo-zones-calibrator`) additionally need the region-wildcard foundation-model ARN (`arn:aws:bedrock:*::foundation-model/anthropic.claude-sonnet-4-6*`) so the fan-out target region succeeds. The shim's Bedrock permissions were removed entirely — it may only `lambda:InvokeFunction` on the `demo-vlm-gateway` function ARN and `iot:Publish` on `demo/*/street/narrative` and `demo/*/cmd/narrate`. The gateway's `iot:Publish` is likewise scoped to `demo/*/street/narrative` and `demo/*/street/model_cost`, and its SSM read to `/demo/vlm/*`. (Exception: the older `demo-booth-wine-agent` still uses broad `bedrock:InvokeModel` and KVS grants.)

### 7.2 Greengrass TES Role (`demo-nvr-tes-role`)

Assumed by `credentials.iot.amazonaws.com`; this is the identity edge components use for AWS calls. Grants: KVS producer + WebRTC master actions (DescribeStream/CreateStream/PutMedia/GetDataEndpoint, DescribeSignalingChannel/GetSignalingChannelEndpoint/GetIceServerConfig/ConnectAsMaster, ...), IoT connect/publish/receive/subscribe, `greengrass:*` (self-management), CloudWatch Logs, read on the artifacts bucket, `s3:PutObject` restricted to the `snapshots/*` prefix, and `lambda:InvokeFunction` on exactly `demo-booth-wine-agent` and `demo-street-narrator` (string-templated ARNs to avoid cross-stack synth dependencies).

### 7.3 IoT Policies and Dashboard Guest Role

`demo-nvr-policy` (edge) is intentionally permissive (`Resource: "*"` for connect/publish/subscribe/receive) — single-tenant demo scale. The dashboard uses a Cognito Identity Pool unauthenticated role with IoT connect/subscribe/receive/publish plus `AttachPolicy`/`AttachPrincipalPolicy`, and KVS WebRTC viewer actions (`ConnectAsViewer`, `GetIceServerConfig`, ...). `allow_classic_flow=True` is required for KVS access from unauthenticated identities, and resources stay `"*"` because the `cognito-identity.amazonaws.com:sub` policy variable does not resolve for unauthenticated roles.

## 8. KVS Resources (DemoKvs)

Four video streams, all `DataRetentionInHours=1` (C-01): `demo-street-live`, `demo-street-recorded`, `demo-booth-bar-live`, `demo-booth-bar-recorded`. Only the booth streams have an active producer (kvs.producer); the street path has moved to WebRTC, and the stream consumers (narrator/wine-agent `GetMedia`) are legacy fallbacks.

Seven signaling channels, all `SINGLE_MASTER` with 60 s message TTL: `demo-street-signaling`, `demo-nvr-recorded-traffic`, `demo-nvr-live-traffic`, and the per-thing/per-role set actually used by the edge components — `nvr-live-street-signaling`, `nvr-live-booth-signaling`, `nvr-recorded-street-signaling`, `nvr-recorded-booth-signaling`.

## 9. Bedrock Models

| Model | Access | Used by |
| --- | --- | --- |
| `twelvelabs.pegasus-1-2-v1:0` (Pegasus 1.2, video VLM) | regional foundation model | `demo-vlm-gateway` (street/safety video), `demo-booth-wine-agent` |
| `global.anthropic.claude-sonnet-4-6` | global cross-region inference profile | `demo-vlm-gateway` (`zone_suggest`), `demo-zones-calibrator` (direct) |
| `apac.anthropic.claude-haiku-4-5-20251001-v1:0` | APAC inference profile | `demo-vlm-gateway` cascade second pass |

Pegasus is the single external-model exception (no AWS-native video VLM of equivalent capability) and rejects concurrent invocations — hence `reserved_concurrent_executions=1` on the shim, and serial fan-in through the gateway.

## 10. Greengrass Artifact Flow (DemoNvr)

1. **`nvr_stack.py` → S3.** For each of `com.demo.nvr.kvs.producer`, `com.demo.nvr.street.analyze`, `com.demo.wine.select`, the stack uploads `greengrass/components/{comp}/artifacts/1.0.0/` to `s3://demo-nvr-artifacts-{account}-{region}/{comp}/{version}/` and the recipe directory to `recipes/{comp}/`. There is no version-override table: the on-disk version is fixed at `1.0.0`, and the recipe's `ComponentVersion` field is re-read at synth (`_read_component_version`, three-segment SemVer enforced — synth aborts on a malformed or missing field) to determine the S3 prefix. Deployments use `prune=False` so older objects pinned by previously registered component versions survive. `register-nvr.sh` and `buildspec.yml` upload to `scripts/` and `codebuild/`.
2. **CodeBuild pre-build.** The `demo-nvr-kvs-sdk-build` project (`aws/codebuild/standard:7.0`, `BUILD_GENERAL1_LARGE`, privileged for Docker-in-Docker) compiles the KVS Producer SDK GStreamer plugin and uploads `libgstkvssink.so` + `kvs-libs.tar.gz` to `com.demo.nvr.kvs.producer/1.0.0/`. A custom resource fires the first build on `cdk deploy` without waiting for completion, so deploys stay fast; NVR hosts download binaries instead of compiling.
3. **`register-nvr.sh` on the device.** Waits for the CodeBuild outputs, installs them, registers component versions from the S3 recipes (substituting `{greengrassArtifactsBucket}` and `{componentVersion}`), provisions the Nucleus, and creates the initial thing-level deployment — injecting `Thing`, `RtspUrl`, `SignalingChannel`, the kvs.producer `Cameras` array, and `SnapshotBucket` (= `ARTIFACTS_BUCKET`) through `configurationUpdate.merge`. Full device-side detail: [./edge.md](./edge.md).

The stack also creates the `demo-nvr-group` Thing Group (deployment target), the TES role and role alias, and outputs the exact bootstrap command (`sudo AWS_REGION=... ARTIFACTS_BUCKET=... bash register-nvr.sh`).

## 11. Developer Tools

`cloud/tools/` contains operator/development scripts (not deployed): `demo_runner.py`, `publish_event.py`, `upload_video.py`, `benchmark_kvs.py`, `e2e_test.py`. Lambda unit tests live next to each function under `cloud/lambdas/{fn}/tests/`.

## Related Documents

- System architecture: [./architecture.md](./architecture.md)
- Edge tier (Greengrass components): [./edge.md](./edge.md)
- Operations and runbooks: [./operations.md](./operations.md)
- Installation: [./INSTALL.md](./INSTALL.md)
