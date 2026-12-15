# Installation & Deployment Guide

End-to-end setup for the Edge VLM NVR demo: 12 CDK stacks, an (optional)
EC2-simulated edge NVR, and the React dashboard. Everything was verified on a
fresh AWS account in `ap-northeast-2`.

- [0. Prerequisites](#0-prerequisites)
- [1. One-time preparation](#1-one-time-preparation)
- [2. Cloud stacks (CDK)](#2-cloud-stacks-cdk)
- [3. Edge NVR](#3-edge-nvr)
- [4. Dashboard](#4-dashboard)
- [5. Feed demo video](#5-feed-demo-video)
- [6. Verify](#6-verify)
- [7. Teardown](#7-teardown)

---

## 0. Prerequisites

| Requirement | Notes |
|---|---|
| AWS account + admin-ish credentials | `export AWS_PROFILE=<your-profile>` |
| **Amazon Bedrock model access** | Enable **TwelveLabs Pegasus 1.2** (video) and **Anthropic Claude Sonnet 4.6 / Haiku 4.5** (vision) in `ap-northeast-2`. Without this the VLM calls degrade gracefully but produce no narratives. |
| Python 3.12+ | CDK app + all Lambda/test code |
| Node.js 20+ | dashboard build + CDK CLI |
| AWS CDK CLI matching `aws-cdk-lib` | If your global `cdk` is older, use `npx aws-cdk@latest` everywhere below |
| `make`, `curl`, `tar` | ffmpeg layer download |

```bash
export AWS_PROFILE=<your-profile>
export AWS_REGION=ap-northeast-2
```

## 1. One-time preparation

### 1.1 Build the ffmpeg Lambda layer (required)

```bash
make -C infra/layers/ffmpeg
```

Downloads a static Linux ffmpeg (~80 MB, gitignored) into
`infra/layers/ffmpeg/bin/`. Two Lambdas mount it as a layer at
`/opt/bin/ffmpeg`:

- `booth_wine_agent` — remuxes KVS MKV clips to MP4 for Pegasus
- `vlm_gateway` — remuxes edge fMP4 ring-buffer slices before Bedrock calls

Skipping this step yields an **empty layer** and a runtime
`FileNotFoundError: /opt/bin/ffmpeg`.

### 1.2 Bootstrap the CDK environment (first deploy per account/region)

```bash
cd infra
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
npx aws-cdk@latest bootstrap
```

`bootstrap` provisions the CDK asset bucket/roles (`CDKToolkit` stack) that
every `cdk deploy` uses to upload Lambda zips, the ffmpeg layer, and
Greengrass artifacts.

## 2. Cloud stacks (CDK)

### What each stack creates

| Stack | Resources | Why it exists |
|---|---|---|
| `DemoNetwork` | VPC (2 AZ, **0 NAT gateways**), security groups for NVR/CCTV hosts | Network home for the optional EC2 edge hosts. No NAT = no idle cost; hosts use public subnets |
| `DemoStorage` | 5 DynamoDB tables (`demo-events`, `demo-counts`, `demo-alerts`, `demo-booth-interactions`, `demo-vlm-usage`), all on-demand + streams | Events/alerts drive Lambda fan-out via DDB Streams; `vlm-usage` is the per-call VLM cost ledger |
| `DemoAlert` | 3 SNS topics (staff / security / safety) | `alert_handler` routes events to the right audience |
| `DemoKvs` | 4 KVS video streams + WebRTC signaling channels | Live video transport: streams for HLS/GetClip, signaling for sub-second WebRTC |
| `DemoIot` | IoT policy for edge things | MQTT publish/subscribe permissions for Greengrass components |
| `DemoAdmin` | Cognito **User Pool** + client | Login for the `/admin` console (SRP flow only — no password auth over the wire) |
| `DemoBooth` | `booth_wine_agent` Lambda + ffmpeg layer | The wine-pickup analysis agent (Pegasus clip summary + Claude wine identification) invoked directly by the edge |
| `DemoFunctions` | 10 Lambdas, API Gateway, `vlm_shared` layer, CloudWatch alarms | REST API (`/cameras`, `/events`, `/admin/*`, `/api/zones/*`, `/vlm/analyze`), the **VLM gateway** (model routing + cost metering), the street narrator, DDB-stream consumers |
| `DemoDashboard` | S3 bucket + CloudFront, Cognito **Identity Pool** (guest), IoT policy | Hosts the SPA; guest identity gives browsers subscribe-only MQTT + KVS signaling access. Outputs feed `dashboard/.env.production` |
| `DemoNvr` | Greengrass artifacts S3 bucket, component upload (all `1.0.0`), Thing group, TES role/alias, CodeBuild project | Everything an NVR needs to register itself: `register-nvr.sh` pulls recipes/artifacts from this bucket. CodeBuild cross-compiles the KVS Producer SDK (`libgstkvssink.so`) once and drops it next to the `kvs.producer` artifacts |
| `DemoNvrRecorded` *(optional)* | EC2 GPU NVR + EC2 "CCTV" running MediaMTX | Fully self-contained demo: MediaMTX replays mp4s as RTSP cameras so the **entire edge pipeline runs without physical cameras** |
| `DemoNvrLive` *(optional)* | EC2 GPU NVR joined to the same Thing group | Variant wired to real PoE cameras (RTSP URLs via deployment config) |

Deploy in three waves (later stacks consume earlier stacks' resources):

> **How far to deploy (by goal):**
> - **Path B — verify "video → inference" only:** Wave 1 + 2 + Bedrock model access + ffmpeg layer is enough. Verify with `cloud/tools/demo_runner.py` (no EC2 GPU cost).
> - **Path A — watch it live on the dashboard:** all of Wave 1 + 2 + 3, plus `DemoNvrRecorded` (EC2) + `DemoNvr` + the mp4 upload ([§5](#5-feed-demo-video)).

```bash
# Wave 1 — foundations (no cross-dependencies, deploy in parallel)
npx aws-cdk@latest deploy DemoNetwork DemoStorage DemoAlert \
    DemoKvs DemoIot DemoAdmin --require-approval never --concurrency 4

# Wave 2 — Lambda compute (needs tables/topics/user pool from wave 1)
npx aws-cdk@latest deploy DemoBooth DemoFunctions --require-approval never

# Wave 3 — frontend hosting + edge artifact plumbing
npx aws-cdk@latest deploy DemoDashboard DemoNvr --require-approval never
```

> `--require-approval never` skips the interactive IAM-diff prompt — fine for
> a demo account, remove it if you want to review every change.
> `--concurrency 4` parallelizes independent stacks.

## 3. Edge NVR

### Option A — EC2-simulated (recommended first run)

Run these in order — upload the mp4s **before** deploying, since the CCTV
instances fetch them from S3 only once, at first boot. Steps 1–2 run from the
**repository root**; step 3 runs from **`infra/`** (the CDK app).

1. From the repository root, grab the dashboard bucket name (created by `DemoDashboard`):

```bash
DASHBOARD_BUCKET=$(aws cloudformation describe-stacks --stack-name DemoDashboard \
  --query "Stacks[0].Outputs[?OutputKey=='DashboardBucketName'].OutputValue" \
  --output text --region ap-northeast-2)
```

2. Upload your demo clips (not included in this repo — see [§5](#5-feed-demo-video);
   paths are relative to the repo root):

```bash
aws s3 cp media/prerecorded/street.mp4 "s3://$DASHBOARD_BUCKET/assets/prerecorded/street.mp4"
aws s3 cp media/prerecorded/booth.mov  "s3://$DASHBOARD_BUCKET/assets/prerecorded/booth.mov"
```

3. Deploy the recorded NVR from the CDK app directory:

```bash
cd infra
npx aws-cdk@latest deploy DemoNvrRecorded --require-approval never
```

The instance user-data runs `infra/scripts/register-nvr.sh` automatically,
which:

1. installs OS deps (GStreamer, Greengrass prerequisites)
2. **waits for the KVS SDK artifacts** built by CodeBuild to appear in S3
3. downloads each component recipe and calls `CreateComponentVersion`
4. installs the Greengrass nucleus with the TES role alias
5. creates the first deployment, merging per-device config
   (`Thing`, `RtspUrl`, `SignalingChannel`, `SnapshotBucket`)

**Upload the prerecorded mp4s first** ([§5](#5-feed-demo-video)): the CCTV
instances fetch them from S3 once, at first boot, so the objects must exist
before this stack comes up (the dashboard bucket from §2 already exists).

### Option B — real hardware

On any Ubuntu 22.04 x86_64 box with cameras:

```bash
# values come from `DemoNvr` stack outputs (BootstrapCommand output shows the full line)
sudo AWS_REGION=ap-northeast-2 \
     ARTIFACTS_BUCKET=demo-nvr-artifacts-<account>-ap-northeast-2 \
     RTSP_URL='rtsp://<user>:<pass>@<camera-ip>/stream1' \
     bash infra/scripts/register-nvr.sh
```

See `docs/camera-setup.md` for PoE camera wiring and RTSP URL formats.

## 4. Dashboard

### 4.1 Configure

```bash
cd dashboard
cp .env.example .env.local          # dev
cp .env.example .env.production     # deploy
```

Fill both from stack outputs (each line in `.env.example` names its source):

| Variable | Stack output |
|---|---|
| `VITE_COGNITO_IDENTITY_POOL_ID` | `DemoDashboard.IdentityPoolId` |
| `VITE_GUEST_ROLE_ARN` | `DemoDashboard.GuestRoleArn` |
| `VITE_IOT_ENDPOINT` | `DemoDashboard.IotEndpoint` |
| `VITE_API_BASE_URL` | `DemoDashboard.ApiBaseUrl` |
| `VITE_ADMIN_USER_POOL_ID` / `VITE_ADMIN_USER_POOL_CLIENT_ID` | `DemoAdmin.AdminUserPoolId` / `.AdminUserPoolClientId` |
| `VITE_MQTT_MODE` | `mock` for offline dev, `live` for real MQTT |

Or auto-generate `.env.production` straight from the deployed stack outputs
(run from `dashboard/`, no manual copying):

```bash
cd dashboard
REGION=ap-northeast-2
out() { aws cloudformation describe-stacks --stack-name "$1" --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" --output text; }

cat > .env.production <<EOF
VITE_AWS_REGION=$REGION
VITE_COGNITO_IDENTITY_POOL_ID=$(out DemoDashboard IdentityPoolId)
VITE_GUEST_ROLE_ARN=$(out DemoDashboard GuestRoleArn)
VITE_IOT_ENDPOINT=$(out DemoDashboard IotEndpoint)
VITE_API_BASE_URL=$(out DemoDashboard ApiBaseUrl)
VITE_ADMIN_USER_POOL_ID=$(out DemoAdmin AdminUserPoolId)
VITE_ADMIN_USER_POOL_CLIENT_ID=$(out DemoAdmin AdminUserPoolClientId)
VITE_MQTT_MODE=live
VITE_DEFAULT_CAMERA_ID=demo-nvr-test-01
EOF

cat .env.production
```

The final `cat` prints the file so you can confirm every value resolved (no
blank lines). Adjust `VITE_DEFAULT_CAMERA_ID` to the camera you want the live
panels to subscribe to.

### 4.2 Install dependencies

Required for **both** local dev (§4.3) and deploy (§4.4) — run once from `dashboard/`:

```bash
npm ci
```

### 4.3 Run locally (optional)

```bash
npm run dev
```

Opens http://localhost:5173. `VITE_MQTT_MODE=mock` works fully offline; set it
to `live` to hit real MQTT/KVS.

> `npm run dev` reads **`.env.local`** (not `.env.production`) — so for live
> video locally, create `.env.local` with the same values (the §4.1
> auto-generate snippet, writing to `.env.local`), then restart the dev server.

### 4.4 Deploy to S3 + CloudFront

Run from the repo root:

```bash
cd ..
DASHBOARD_BUCKET=$(aws cloudformation describe-stacks --stack-name DemoDashboard \
  --query "Stacks[0].Outputs[?OutputKey=='DashboardBucketName'].OutputValue" --output text) \
CF_DISTRIBUTION_ID=$(aws cloudformation describe-stacks --stack-name DemoDashboard \
  --query "Stacks[0].Outputs[?OutputKey=='DistributionId'].OutputValue" --output text) \
CF_DOMAIN=$(aws cloudformation describe-stacks --stack-name DemoDashboard \
  --query "Stacks[0].Outputs[?OutputKey=='DashboardUrl'].OutputValue" --output text) \
./infra/scripts/deploy-dashboard.sh --no-tag
```

The script: type-checks + builds with `.env.production`, stamps the version,
syncs immutable assets with long-cache headers, uploads `index.html` with
`no-cache`, then issues a CloudFront invalidation. `--no-tag` skips creating a
git release tag; `--dry-run` builds without uploading.

### 4.5 Create the admin user

```bash
# the exact command is emitted as the DemoAdmin.AdminCreateUserCommand output
aws cognito-idp admin-create-user \
  --user-pool-id <AdminUserPoolId> \
  --username admin \
  --user-attributes Name=email,Value=admin@example.com \
  --temporary-password '<CHOOSE_A_TEMP_PASSWORD>'
```

First login at `/admin` forces a password change (Cognito SRP flow).

## 5. Feed demo video

The `/recorded/*` scenarios replay MP4s over RTSP (street, booth). The
assets live in the dashboard bucket under `assets/prerecorded/`.

### Bring your own footage

This repository does not ship demo video. Provide two clips you have the
rights to use — a wide foot-traffic view saved as `media/prerecorded/street.mp4`
and a close-up table view saved as `media/prerecorded/booth.mov` — and, if the
footage shows people, the notice and consent your privacy/legal review
requires. Upload them **before** deploying `DemoNvrRecorded` — the CCTV
EC2 instances download from S3 once, at first boot:

```bash
aws s3 cp media/prerecorded/street.mp4 "s3://$DASHBOARD_BUCKET/assets/prerecorded/street.mp4"
aws s3 cp media/prerecorded/booth.mov  "s3://$DASHBOARD_BUCKET/assets/prerecorded/booth.mov"
```

### Swapping footage later

Uploading a new file to S3 is not enough: the CCTV
instances copy the file to `/opt/samples/` only at **first boot**. After
overwriting the S3 object, refresh a running instance via SSM:

```bash
aws ssm send-command --document-name AWS-RunShellScript \
  --targets "Key=instanceids,Values=<CctvStreet-or-CctvBooth-instance-id>" \
  --parameters 'commands=["aws s3 cp s3://<bucket>/assets/prerecorded/street.mp4 /opt/samples/street.mp4 && systemctl restart rtsp-loop-street"]'
```

(For booth use `booth.mov → /opt/samples/booth.mp4` and `rtsp-loop-booth`.)
`infra/scripts/replace-street-mp4.sh` automates this flow for the street
feed against the legacy `DemoNvrTest` harness; check its stack/output
names before pointing it at `DemoNvrRecorded`.

### Push a clip straight into KVS

```bash
./sample/run_kvs_stream.sh              # GStreamer kvssink from a local file
python cloud/tools/upload_video.py ...  # boto3 PutMedia variant
```

## 6. Verify

```bash
# REST API is alive (no auth required)
curl "$API_BASE_URL/cameras"        # → 200, KVS stream list
curl -o /dev/null -w '%{http_code}\n' "$API_BASE_URL/admin/nvr/config"  # → 401 (authorizer works)

# Full test suite
pip install -r requirements-dev.txt
make test            # cloud + edge + infra (dashboard: make test-dashboard)
```

Dashboard smoke: open `DemoDashboard.DashboardUrl` → `/recorded/street`
should show the WebRTC feed with zone overlays once the recorded NVR is up.

## 7. Teardown

```bash
cd infra
npx aws-cdk@latest destroy --all --force
```

Everything is `RemovalPolicy.DESTROY` / `auto_delete_objects=True`, so a full
destroy leaves no residue. The KVS streams keep at most 1 h of video and all
DynamoDB tables are on-demand, so an idle deployed stack costs only a few
dollars per month — but destroy anyway when not demoing.
