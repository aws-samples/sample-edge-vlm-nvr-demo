# Operations Runbook

Day-of-demo procedures for the Edge VLM NVR demo: bringing the NVRs up,
verifying health, running the booth wine and street scenarios, and
recovering from the failures we actually hit.

Related docs: [architecture.md](./architecture.md) ·
[edge.md](./edge.md) · [cloud.md](./cloud.md) ·
[dashboard.md](./dashboard.md) · [INSTALL.md](./INSTALL.md).

All commands assume:

```bash
export AWS_PROFILE=<your-profile>     # aws sso login --profile <your-profile>
export AWS_REGION=ap-northeast-2
aws sts get-caller-identity --query Account --output text   # → <AWS_ACCOUNT_ID>
```

## 1. NVR bring-up & health check

### 1.1 Start the edge hosts

The EC2-simulated NVRs (`DemoNvrRecorded`, optional `DemoNvrLive`)
self-register on first boot via `infra/scripts/register-nvr.sh` (user
data): OS deps, CodeBuild-built KVS SDK binaries, component version
registration, Greengrass nucleus install (`--provision true`, thing group
`demo-nvr-group`), and the first per-thing deployment. Real hardware runs
the same script — see [INSTALL.md §3](./INSTALL.md#3-edge-nvr).

If the instances exist but are stopped, start them; Greengrass and all
components auto-start as a systemd service. The dashboard `/admin` →
**NVR Control** tab lists the NVR instances and offers reboot / redeploy
without touching the console.

### 1.2 Component status (the first thing to check)

```bash
aws greengrassv2 list-installed-components \
  --core-device-thing-name nvr-live \
  --query 'installedComponents[?starts_with(componentName,`com.demo`)].[componentName,componentVersion,lifecycleState]' \
  --output table
# repeat with --core-device-thing-name nvr-recorded
```

Expected on both devices — all components are version `1.0.0`:

| Component | State |
|---|---|
| `com.demo.nvr.street.analyze` | `RUNNING` |
| `com.demo.wine.select` | `RUNNING` |
| `com.demo.nvr.kvs.producer` | `RUNNING` |

Deployment status per device:

```bash
aws greengrassv2 list-effective-deployments \
  --core-device-thing-name nvr-live \
  --query 'effectiveDeployments[].[deploymentName,coreDeviceExecutionStatus,modifiedTimestamp]' \
  --output table
```

Anything other than `SUCCEEDED`/`COMPLETED` → read the device logs.

### 1.3 Logs (on the NVR host)

```bash
sudo tail -f /greengrass/v2/logs/com.demo.nvr.street.analyze.log
sudo tail -f /greengrass/v2/logs/com.demo.wine.select.log
sudo tail -f /greengrass/v2/logs/com.demo.nvr.kvs.producer.log
sudo tail -f /greengrass/v2/logs/greengrass.log        # nucleus / deployments
```

### 1.4 MQTT traffic sanity

IoT Console → MQTT test client → subscribe to `demo/#`, or from a machine
with device certs:

```bash
mosquitto_sub -h "$IOT_ENDPOINT" --cafile AmazonRootCA1.pem \
  --cert client.crt --key client.key -t 'demo/#' -v
```

Healthy idle traffic: `demo/<thing>/street/result` (per inference),
`demo/<thing>/street/zone_metrics` (every 5 s),
`demo/<thing>/street/narrative` (every ~15 s), `demo/nvr/<device>/status`.

## 2. Dashboard deployment

Local verification first:

```bash
cd dashboard
npm ci && npm run lint && npm test && npm run build
```

Then deploy with `infra/scripts/deploy-dashboard.sh` — it builds with
`.env.production`, verifies the version stamp inside the bundle, syncs
immutable assets (long cache), uploads `index.html` with `no-cache`, and
issues a CloudFront invalidation. Three env vars are **required** (values
come from the `DemoDashboard` stack outputs):

```bash
DASHBOARD_BUCKET=<DashboardBucketName> \
CF_DISTRIBUTION_ID=<DistributionId> \
CF_DOMAIN=<DashboardUrl> \
./infra/scripts/deploy-dashboard.sh --no-tag     # --dry-run builds only
```

Full walkthrough (including the one-liner that resolves the outputs):
[INSTALL.md §4](./INSTALL.md#4-dashboard). Admin login uses the Cognito
User Pool (SRP); create the first user with the command emitted as the
`DemoAdmin` stack output (`AdminCreateUserCommand`).

## 3. Booth wine demo procedure

The scenario: a bar camera watches a wine display; picking up a bottle
opens an interaction cycle that ends in an AI staff briefing — and no
attendee video is ever persisted (RAM ring buffer + 1 h KVS retention).

### 3.1 Pre-checks

- `com.demo.wine.select` is `RUNNING` on the target thing (§1.2).
- Camera framing: bottles clearly visible and well lit; the trigger is a
  bottle-center movement of **≥30 px across 2 consecutive inferences**.
- Open any dashboard page — booth toasts are global. `/live/*` surfaces
  LIVE cycles, `/recorded/*` REC cycles, `/admin` both. `/live/booth` and
  `/recorded/booth` additionally show a recent-cycle debug list.

### 3.2 Trigger → cycle → toast/modal

Natural trigger: pick a bottle up, hesitate, put it back, repeat. Manual
trigger (rehearsal, or YOLO missed the pickup) — publish to the trigger
topic; `wine.select` fabricates a cycle exactly like a real detection:

```bash
aws iot-data publish \
  --topic 'demo/nvr-recorded/booth/trigger' \
  --cli-binary-format raw-in-base64-out \
  --payload '{"wine_count": 2}'
```

(The legacy alias `demo/wine/booth-bar-<env>/trigger` also works. A manual
trigger is ignored if a cycle is already active.)

What you should see, in order:

1. **Toast `detected`** (~4 s) — the edge published `booth/event`.
2. **Toast `observing`** — 1 Hz heartbeats with a tick/move counter while
   the edge tracks engagement for ~10 s (`EventDelaySecs`).
3. **Toast `uploading`** — the edge sliced `[T-5, T+5]` from its in-RAM
   fMP4 ring buffer and invoked the `booth_wine_agent` Lambda directly.
4. **Toasts `fetching` → `analyzing`** — Lambda timeline steps arrive on
   `booth/agent_timeline`: Pegasus summarizes the clip, then Claude
   identifies the wine and writes the briefing.
5. **Toast `ready`** with a view action — `booth/guide_card` arrived. The
   modal shows clip replay (KVS HLS), wine detail, and the analysis
   (situation / behavior / estimate / action / urgency).

Cycle cooldown is 30 s. A cycle can legitimately end `skipped`:
`duplicate` (overlapping triggers deduped) or `low engagement` (visitor
walked away, no briefing) — both are normal, narrate accordingly. If the
card shows **fallback mode**, the VLM call failed and a static card was
rendered; the demo continues.

## 4. Street demo procedure

Open `/live/street` (PoE cameras) or `/recorded/street` (MediaMTX replay).
Expected within a few seconds:

- **WebRTC video** with zone polygons and track boxes baked into the
  frames on the edge (what you see is exactly what the model saw).
- **Zone occupancy card** updating every 5 s from
  `demo/<thing>/street/zone_metrics` — aware → approach → engage funnel,
  dwell times, engagement rate, 60 s peak concurrency.
- **Narrative feed** — every ~15 s the edge invokes
  `demo-street-narrator` (a thin shim that delegates to
  `demo-vlm-gateway`), which remuxes the 5 s clip, calls Pegasus, and
  publishes to `demo/<thing>/street/narrative` with model, latency, and
  per-call cost.

On-demand narrative (don't wait for the interval while presenting):

```bash
curl -X POST "$API_BASE_URL/street/narrative" \
  -H 'content-type: application/json' \
  -d '{"thing": "nvr-recorded"}'
# → 202; publishes demo/nvr-recorded/cmd/narrate to the edge
```

To swap the recorded street footage:
`DASHBOARD_BUCKET=<bucket> ./infra/scripts/replace-street-mp4.sh --file
my-street.mp4` (uploads to `assets/prerecorded/`, restarts the MediaMTX
loop via SSM — see [INSTALL.md §5](./INSTALL.md#5-feed-demo-video)).

## 5. Common failures & recovery

### 5.1 No video on the dashboard

1. Components `RUNNING`? (§1.2)
2. Signaling channel exists and the edge master is connected:
   `aws kinesisvideo describe-signaling-channel --channel-name
   nvr-recorded-street-signaling`
3. Browser devtools console — the viewer logs signaling/ICE errors and
   retries on a fixed `1/2/4/5 s` backoff, **except**
   `AccessDeniedException`, which is permanent (guest role IAM problem →
   fix the policy, then reload the page).

### 5.2 RTSP source dropped or URL changed

`street.analyze` reads RTSP with `rtsp_transport=tcp` and a 10 s read
timeout; on EOF/disconnect it reopens with a short fixed backoff — a
camera power-cycle self-heals. To *change* a URL: `/admin` → Cameras →
edit RTSP URL (`PUT /admin/cameras/{name}/rtsp` stores it in SSM and
publishes a reload command; watch `demo/nvr/<device>/status/rtsp` for
`applying`/`error`). If the stream does not recover, `/admin` →
NVR Control → redeploy (re-dispatches the last Greengrass deployment) or
reboot the instance.

### 5.3 Narratives missing or degraded

- **Silent feed** → check `demo-street-narrator` and `demo-vlm-gateway`
  CloudWatch logs; confirm Bedrock model access (Pegasus 1.2, Claude) in
  the region.
- **`degraded_reason` present in the payload** (dashboard shows a
  fallback narrative): the chain *worked* but a step failed — by design
  the pipeline never goes silent (C-04). Typical reasons:
  `gateway_unreachable` (shim could not invoke the gateway), or
  parse/remux failures inside the gateway. Fix the cause; no restart
  needed.
- **Do not raise narrator concurrency.** `demo-street-narrator` runs
  with `reserved_concurrent_executions=1` on
  purpose: Pegasus rejects concurrent invocations (~70 % failure at
  2 concurrent, 0 % serial). Slow is better than failed.

### 5.4 Zones drawn wrong (camera moved / bumped)

Symptoms: funnel counts nonsense, "approach" band floating in the sky.
Recalibrate from the dashboard — no JSON editing:

1. `/admin` → **Zones** → pick the thing (`nvr-live` / `nvr-recorded`).
2. Load the latest snapshot — the edge uploads one clean pre-overlay frame
   to `s3://<artifacts-bucket>/snapshots/<thing>/latest.jpg` every 5 min.
3. **Suggest** — Claude vision proposes fresh 5-zone polygons for the
   current angle; preview them over the snapshot.
4. **Apply** — merges `Zones`/`LinePass` into the component's
   `configurationUpdate` and creates a new Greengrass deployment; the
   component restarts with the new polygons (allow ~1–2 min).

If suggestions look mirrored or implausible, retake the snapshot and run
Suggest again; apply only what visibly matches the scene.

### 5.5 Booth toast never appears

1. MQTT connected? (Header indicator; the deployed build must have
   `VITE_MQTT_MODE=live`.)
2. Route env filter — a REC cycle will not toast on `/live/*`; check
   `/admin`, which shows both envs.
3. `wine.select` log shows the cycle but nothing arrived? Check
   `booth_wine_agent` CloudWatch logs and its ffmpeg layer — a missing
   layer fails the clip remux
   ([INSTALL.md §1.1](./INSTALL.md#11-build-the-ffmpeg-lambda-layer-required)).

## 6. Useful CLI snippets

```bash
# Component & deployment state (the two you'll use most)
aws greengrassv2 list-installed-components --core-device-thing-name nvr-recorded \
  --query 'installedComponents[?starts_with(componentName,`com.demo`)].[componentName,componentVersion,lifecycleState]' --output table
aws greengrassv2 list-effective-deployments --core-device-thing-name nvr-recorded \
  --query 'effectiveDeployments[].[deploymentName,coreDeviceExecutionStatus]' --output table

# Manual booth trigger
aws iot-data publish --topic 'demo/nvr-recorded/booth/trigger' \
  --cli-binary-format raw-in-base64-out --payload '{"wine_count": 2}'

# KVS resources
aws kinesisvideo describe-signaling-channel --channel-name nvr-recorded-street-signaling
aws kinesisvideo describe-stream --stream-name demo-booth-bar-recorded

# SNS alert plumbing (staff / security / safety)
aws sns list-subscriptions-by-topic \
  --topic-arn arn:aws:sns:ap-northeast-2:<AWS_ACCOUNT_ID>:demo-staff-alert

# End-to-end / load helpers
python cloud/tools/e2e_test.py          # cloud-side event → alert path
python cloud/tools/publish_event.py     # inject a single MQTT event
python cloud/tools/benchmark_kvs.py     # KVS ingest latency check
```

## 7. Demo-day checklist

1. `aws sts get-caller-identity` — right account, fresh SSO session.
2. §1.2 on both things: all `com.demo.*` components `1.0.0` `RUNNING`.
3. Dashboard deployed + CloudFront invalidated (§2); hard-reload the booth
   browser.
4. Golden path by hand: `/live/street`, `/recorded/street`,
   `/recorded/booth` (manual trigger → modal), `/admin` login.
5. MQTT test client on `demo/#` on a side screen; SNS subscriptions
   confirmed (§6).
6. Fallback assets ready: pre-recorded street mp4 uploaded, and remember
   the UI keeps working in degraded/fallback modes — narrate them instead
   of hiding them.
