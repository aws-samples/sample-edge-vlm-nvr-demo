#!/usr/bin/env bash
#
# register-nvr.sh — Bootstrap a Linux host as a Greengrass Core NVR device.
#
# Performs (idempotent):
#   1. OS deps (no build tools — native .so are pre-built via CodeBuild)
#   2. Fetch pre-built libgstkvssink.so + kvs-libs.tar.gz from S3 artifacts bucket
#   3. Register Greengrass component versions from recipes (S3 → inline-recipe)
#   4. Install Greengrass Nucleus with --provision true (creates IoT Thing + cert + role alias)
#   5. Create initial Greengrass deployment targeting the NVR thing group
#
# The KVS Producer SDK itself is compiled by the `demo-nvr-kvs-sdk-build`
# CodeBuild project defined in DemoNvr; this script only downloads.
#
# Required environment variables:
#   AWS_REGION        AWS region (e.g. ap-northeast-2)
#   ARTIFACTS_BUCKET  S3 bucket from NvrStack output (DemoNvr.ArtifactsBucketName)
#   THING_NAME        IoT Thing name (e.g. nvr-live, nvr-recorded)
#   NVR_ENV           Environment: 'live' or 'recorded'
#                     - live: fetches RTSP URLs from SSM parameters
#                     - recorded: uses static CCTV EC2 RTSP URLs
#
# Optional:
#   THING_GROUP     (default: demo-nvr-group)
#   TES_ROLE_ALIAS  (default: demo-nvr-tes-alias)
#   TES_ROLE_NAME   (default: demo-nvr-tes-role — must match NvrStack TES role)
#
# Usage (EC2 user-data): see NvrTestStack.nvr_instance user_data.
#
set -euo pipefail

: "${AWS_REGION:?AWS_REGION required}"
: "${ARTIFACTS_BUCKET:?ARTIFACTS_BUCKET required}"
: "${THING_NAME:?THING_NAME required (e.g. nvr-live or nvr-recorded)}"
: "${NVR_ENV:?NVR_ENV required (live or recorded)}"

case "$NVR_ENV" in
  live|recorded) ;;
  *) echo "ERROR: NVR_ENV must be 'live' or 'recorded' (got '$NVR_ENV')" >&2; exit 1 ;;
esac

resolve_iot_cred_endpoint() {
  # Account-scoped IoT credentials endpoint — mTLS.
  aws iot describe-endpoint --region "$AWS_REGION" \
    --endpoint-type iot:CredentialProvider \
    --query endpointAddress --output text
}

# kvssink IoT role alias credential provider
IOT_ROLE_ALIAS_KVS="${IOT_ROLE_ALIAS_KVS:-demo-nvr-kvs-streamer-alias}"
IOT_CERT_DIR="${IOT_CERT_DIR:-/greengrass/v2}"
IOT_CREDENTIAL_ENDPOINT="${IOT_CREDENTIAL_ENDPOINT:-$(resolve_iot_cred_endpoint)}"

THING_GROUP="${THING_GROUP:-demo-nvr-group}"
TES_ROLE_ALIAS="${TES_ROLE_ALIAS:-demo-nvr-tes-alias}"
TES_ROLE_NAME="${TES_ROLE_NAME:-demo-nvr-tes-role}"

# RTSP source resolution: live fetches from SSM, recorded uses static CCTV EC2
if [ "$NVR_ENV" = "live" ]; then
  STREET_RTSP=$(aws ssm get-parameter --region "$AWS_REGION" --name "/demo/nvr/$THING_NAME/rtsp/street" --query Parameter.Value --output text)
  BOOTH_RTSP=$(aws ssm get-parameter --region "$AWS_REGION" --name "/demo/nvr/$THING_NAME/rtsp/booth" --query Parameter.Value --output text)
else
  # NOTE: CCTV private IPs are assigned dynamically, so these literals are only
  # a last-resort fallback. The deploying stack should pass the real CCTV IPs
  # via STREET_RTSP / BOOTH_RTSP env vars (honored here).
  STREET_RTSP="${STREET_RTSP:-rtsp://10.0.0.130:8554/street}"
  BOOTH_RTSP="${BOOTH_RTSP:-rtsp://10.0.0.134:8554/booth}"
fi

STREET_SIGNALING="$THING_NAME-street-signaling"
BOOTH_SIGNALING="$THING_NAME-booth-signaling"

COMPONENTS=(com.demo.nvr.kvs.producer com.demo.nvr.street.analyze com.demo.wine.select)
# Populated at runtime from each recipe's ComponentVersion field
# (see register_component_versions). No hardcoded versions here —
# recipe YAML is the single source of truth.
declare -A COMPONENT_VERSIONS=()
GG_ROOT="/greengrass/v2"
KVS_WAIT_SECONDS="${KVS_WAIT_SECONDS:-1800}"  # max 30 min for first-time build

log() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }

install_os_deps() {
  log "Installing OS packages"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends \
    curl wget unzip ca-certificates jq python3 python3-pip python3-yaml \
    default-jre awscli \
    gstreamer1.0-tools gstreamer1.0-plugins-base \
    gstreamer1.0-plugins-good gstreamer1.0-plugins-bad \
    gstreamer1.0-plugins-ugly gstreamer1.0-libav \
    liblog4cplus-2.0.5 python3-gi python3-gi-cairo gir1.2-gst-plugins-base-1.0 \
    libcurl4 libssl3 libcurl4-openssl-dev
}

wait_for_kvs_artifacts() {
  local key_prefix="s3://${ARTIFACTS_BUCKET}/com.demo.nvr.kvs.producer/1.0.0"
  local deadline=$(( $(date +%s) + KVS_WAIT_SECONDS ))
  log "Waiting for pre-built KVS SDK artifacts in ${key_prefix}"
  while [ "$(date +%s)" -lt "$deadline" ]; do
    if aws s3 ls "${key_prefix}/libgstkvssink.so" --region "$AWS_REGION" >/dev/null 2>&1 \
       && aws s3 ls "${key_prefix}/kvs-libs.tar.gz" --region "$AWS_REGION" >/dev/null 2>&1; then
      log "KVS artifacts ready in S3"
      return 0
    fi
    log "…still waiting (30s). Build happens in CodeBuild 'demo-nvr-kvs-sdk-build'."
    sleep 30
  done
  log "ERROR: KVS artifacts did not appear within ${KVS_WAIT_SECONDS}s"
  log "       Check: aws codebuild list-builds-for-project --project-name demo-nvr-kvs-sdk-build"
  return 1
}

install_kvs_sdk_binaries() {
  local key_prefix="s3://${ARTIFACTS_BUCKET}/com.demo.nvr.kvs.producer/1.0.0"
  log "Fetching pre-built KVS Producer SDK binaries from S3"
  mkdir -p /opt/kvs-sdk/build
  aws s3 cp --region "$AWS_REGION" "${key_prefix}/libgstkvssink.so" /opt/kvs-sdk/build/libgstkvssink.so
  aws s3 cp --region "$AWS_REGION" "${key_prefix}/kvs-libs.tar.gz"  /tmp/kvs-libs.tar.gz
  tar xzf /tmp/kvs-libs.tar.gz -C /opt/kvs-sdk/build/
  # Mirror register-nvr recipe layout expectations
  cp /opt/kvs-sdk/build/libgstkvssink.so /usr/lib/x86_64-linux-gnu/gstreamer-1.0/libgstkvssink.so
  chmod 755 /usr/lib/x86_64-linux-gnu/gstreamer-1.0/libgstkvssink.so
  chmod 755 /opt/kvs-sdk/build/libKinesisVideoProducer.so 2>/dev/null || true
  chmod 755 /opt/kvs-sdk/build/libcproducer.so.* 2>/dev/null || true
  chmod 755 /opt/kvs-sdk/build/libkvsCommonCurl.so.* 2>/dev/null || true
  ln -sf /opt/kvs-sdk/build/libcproducer.so.* /opt/kvs-sdk/build/libcproducer.so.1 2>/dev/null || true
  ln -sf /opt/kvs-sdk/build/libkvsCommonCurl.so.* /opt/kvs-sdk/build/libkvsCommonCurl.so.1 2>/dev/null || true
  echo "/opt/kvs-sdk/build" > /etc/ld.so.conf.d/kvs.conf
  ldconfig
  log "KVS SDK binaries installed"
}

register_component_versions() {
  log "Registering Greengrass component versions"
  local workdir; workdir=$(mktemp -d)
  local acct; acct=$(aws sts get-caller-identity --query Account --output text)
  for comp in "${COMPONENTS[@]}"; do
    # Recipe yaml filenames vary (1.0.0 / 1.1.0 / etc) — auto-pick the first
    # yaml under recipes/{comp}/. NvrStack uploads exactly one yaml per
    # component, so this is unambiguous.
    local src_key
    src_key=$(aws s3 ls --region "$AWS_REGION" \
      "s3://${ARTIFACTS_BUCKET}/recipes/${comp}/" \
      | awk '{print $NF}' | grep -E '\.ya?ml$' | head -n1)
    if [ -z "$src_key" ]; then
      log "ERROR: no recipe yaml under recipes/${comp}/ in S3"
      exit 1
    fi
    src_key="recipes/${comp}/${src_key}"
    local yaml_in="${workdir}/${comp}.yaml"
    aws s3 cp --region "$AWS_REGION" "s3://${ARTIFACTS_BUCKET}/${src_key}" "$yaml_in"

    # Parse ComponentVersion (three-segment SemVer — Greengrass requirement).
    # Mirrors infra/stacks/nvr_stack.py:_VERSION_RE so synth-time and boot-time
    # validation reject the same inputs (a divergent bash regex previously
    # accepted unbalanced quotes and silently truncated 4-segment versions).
    local ver
    ver=$(python3 -c "
import re, sys
with open('${yaml_in}') as f: text = f.read()
m = re.search(r'^\s*ComponentVersion:\s*[\"\\']?([0-9]+\.[0-9]+\.[0-9]+)[\"\\']?\s*\$', text, re.M)
print(m.group(1) if m else '', end='')
")
    if [ -z "$ver" ]; then
      log "ERROR: ComponentVersion (three-segment SemVer) not found or malformed in ${yaml_in}"
      log "       Expected: ComponentVersion: \"1.0.6\" (or unquoted 1.0.6)"
      exit 1
    fi
    COMPONENT_VERSIONS[$comp]="$ver"

    # Substitute both placeholders before YAML→JSON conversion.
    sed -i "s|{greengrassArtifactsBucket}|${ARTIFACTS_BUCKET}|g" "$yaml_in"
    sed -i "s|{componentVersion}|${ver}|g" "$yaml_in"

    local json_out="${workdir}/${comp}-${ver}.json"
    python3 -c "
import json, sys, yaml
with open('${yaml_in}') as f: d = yaml.safe_load(f)
with open('${json_out}', 'w') as f: json.dump(d, f)
"

    # Check existing version
    if aws greengrassv2 describe-component \
         --region "$AWS_REGION" \
         --arn "arn:aws:greengrass:${AWS_REGION}:${acct}:components:${comp}:versions:${ver}" \
         >/dev/null 2>&1; then
      log "  ${comp} ${ver} already registered"
    else
      aws greengrassv2 create-component-version \
        --region "$AWS_REGION" \
        --inline-recipe "fileb://${json_out}" >/dev/null
      log "  ${comp} ${ver} registered"
    fi
  done
}

install_greengrass_nucleus() {
  if [ -d "${GG_ROOT}" ] && systemctl is-active --quiet greengrass 2>/dev/null; then
    log "Greengrass Nucleus already provisioned — skipping"
    return
  fi
  log "Installing Greengrass Nucleus (thing=${THING_NAME}, group=${THING_GROUP})"
  local installer="/tmp/GreengrassInstaller"
  rm -rf "$installer"
  # The "latest" URL has no published static checksum. As a
  # supply-chain guard, (1) fetch over HTTPS from the official AWS CloudFront
  # origin, and (2) verify the archive is a well-formed zip before use. For
  # production, pin a specific nucleus version and verify its SHA-256.
  curl -sSL https://d2s8p88vqu9w66.cloudfront.net/releases/greengrass-nucleus-latest.zip -o /tmp/ggi.zip
  if ! unzip -tq /tmp/ggi.zip >/dev/null 2>&1; then
    echo "ERROR: greengrass nucleus download failed integrity check (not a valid zip)" >&2
    rm -f /tmp/ggi.zip
    exit 1
  fi
  unzip -q /tmp/ggi.zip -d "$installer"
  java -Droot="${GG_ROOT}" -Dlog.store=FILE \
    -jar "${installer}/lib/Greengrass.jar" \
    --aws-region "$AWS_REGION" \
    --thing-name "$THING_NAME" \
    --thing-group-name "$THING_GROUP" \
    --tes-role-name "$TES_ROLE_NAME" \
    --tes-role-alias-name "$TES_ROLE_ALIAS" \
    --component-default-user "ggc_user:ggc_group" \
    --provision true \
    --deploy-dev-tools false \
    --setup-system-service true
}

attach_kvs_streamer_policy() {
  # kvssink authenticates to KVS via the IoT role-alias credential provider
  # (mTLS with the Greengrass thing cert). The Greengrass provisioning only
  # authorizes the TES role alias, so without this the cert cannot assume the
  # KVS streamer alias and kvssink fails with HTTP 403 / "Unable to create Iot
  # Credential provider".
  local acct; acct=$(aws sts get-caller-identity --query Account --output text)
  local policy_name="demo-nvr-kvs-streamer-assume"
  local role_alias_arn="arn:aws:iot:${AWS_REGION}:${acct}:rolealias/${IOT_ROLE_ALIAS_KVS}"
  log "Ensuring thing cert may assume KVS streamer role alias (${IOT_ROLE_ALIAS_KVS})"
  if ! aws iot get-policy --region "$AWS_REGION" --policy-name "$policy_name" >/dev/null 2>&1; then
    aws iot create-policy --region "$AWS_REGION" --policy-name "$policy_name" \
      --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":\"iot:AssumeRoleWithCertificate\",\"Resource\":\"${role_alias_arn}\"}]}" >/dev/null
    log "  created IoT policy ${policy_name}"
  fi
  local certs
  certs=$(aws iot list-thing-principals --region "$AWS_REGION" --thing-name "$THING_NAME" --query 'principals[]' --output text)
  for c in $certs; do
    aws iot attach-policy --region "$AWS_REGION" --policy-name "$policy_name" --target "$c" >/dev/null 2>&1 || true
    log "  attached ${policy_name} to ${c}"
  done
}

create_initial_deployment() {
  log "Creating initial Greengrass deployment (3-component unified model)"
  local thing_arn="arn:aws:iot:$AWS_REGION:$(aws sts get-caller-identity --query Account --output text):thing/$THING_NAME"
  local comp_file="/tmp/components.json"

  # Cameras JSON for kvs.producer (booth only)
  local producer_cameras
  producer_cameras=$(python3 -c "import json; print(json.dumps([{
    'camera_id': 'demo-booth-bar-$NVR_ENV',
    'rtsp_url': '$BOOTH_RTSP',
    'stream_name': 'demo-booth-bar-$NVR_ENV'
  }]))")

  # Component config merges
  # kvs.producer requires the IoT role-alias credential provider config
  # (IotCredentialEndpoint + IotThingName); without them the recipe passes
  # empty --iot-endpoint/--iot-thing-name and the producer aborts with
  # "iot config missing keys: ['endpoint', 'thing_name']".
  local producer_cfg
  producer_cfg=$(CAMS="$producer_cameras" REGION="$AWS_REGION" \
    IOT_EP="$IOT_CREDENTIAL_ENDPOINT" THING="$THING_NAME" python3 -c "
import json, os
print(json.dumps({
  'Cameras': json.loads(os.environ['CAMS']),
  'AwsRegion': os.environ['REGION'],
  'IotCredentialEndpoint': os.environ['IOT_EP'],
  'IotThingName': os.environ['THING'],
}))")

  local street_cfg
  street_cfg=$(python3 -c "import json; print(json.dumps({
    'Thing': '$THING_NAME',
    'RtspUrl': '$STREET_RTSP',
    'SignalingChannel': '$STREET_SIGNALING',
    'SnapshotBucket': '$ARTIFACTS_BUCKET'
  }))")

  local wine_cfg
  wine_cfg=$(python3 -c "import json; print(json.dumps({
    'Thing': '$THING_NAME',
    'WineEnv': '$NVR_ENV',
    'CameraId': 'demo-booth-bar-$NVR_ENV',
    'StreamName': 'demo-booth-bar-$NVR_ENV',
    'RtspUrl': '$BOOTH_RTSP',
    'SignalingChannel': '$BOOTH_SIGNALING'
  }))")

  PRODUCER_VERSION="${COMPONENT_VERSIONS[com.demo.nvr.kvs.producer]}" \
  STREET_VERSION="${COMPONENT_VERSIONS[com.demo.nvr.street.analyze]}" \
  WINE_VERSION="${COMPONENT_VERSIONS[com.demo.wine.select]}" \
  PRODUCER_CFG="$producer_cfg" \
  STREET_CFG="$street_cfg" \
  WINE_CFG="$wine_cfg" \
  python3 - "$comp_file" <<'PY'
import json, os, sys
path = sys.argv[1]
payload = {
  "com.demo.nvr.kvs.producer": {
    "componentVersion": os.environ["PRODUCER_VERSION"],
    "configurationUpdate": {
      "merge": os.environ["PRODUCER_CFG"]
    }
  },
  "com.demo.nvr.street.analyze": {
    "componentVersion": os.environ["STREET_VERSION"],
    "configurationUpdate": {
      "merge": os.environ["STREET_CFG"]
    }
  },
  "com.demo.wine.select": {
    "componentVersion": os.environ["WINE_VERSION"],
    "configurationUpdate": {
      "merge": os.environ["WINE_CFG"]
    }
  }
}
open(path, "w").write(json.dumps(payload))
PY

  aws greengrassv2 create-deployment \
    --region "$AWS_REGION" \
    --target-arn "$thing_arn" \
    --deployment-name "demo-nvr-$(date -u +%Y%m%d%H%M%S)" \
    --components "file://${comp_file}" >/dev/null
  log "Deployment dispatched — Greengrass will apply components shortly"
}

main() {
  if [ "$(id -u)" -ne 0 ]; then
    echo "Must run as root (sudo)" >&2; exit 1
  fi
  install_os_deps
  wait_for_kvs_artifacts
  install_kvs_sdk_binaries
  register_component_versions
  install_greengrass_nucleus
  attach_kvs_streamer_policy
  create_initial_deployment
  log "register-nvr.sh complete"
  log "Subsequent deploys: aws greengrassv2 create-deployment --target-arn <thing-group-arn> ..."
}

main "$@"
