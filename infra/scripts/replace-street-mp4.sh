#!/usr/bin/env bash
# replace-street-mp4.sh — Swap the mp4 that CctvStreet loops to RTSP /street.
#
# Does, in order:
#   1. ffprobe the local file to confirm h264 / 1920×1080 / 30fps
#   2. Check S3 bucket versioning (advisory)
#   3. aws s3 cp → overwrite s3://.../assets/prerecorded/street.mp4
#   4. Resolve CctvStreet instance id via CloudFormation outputs
#   5. ssm send-command: cp to bak, download, ffprobe, atomic mv, restart rtsp-loop
#   6. Verify RTSP endpoint via ffprobe inside SSM
#
# Usage:
#   ./infra/scripts/replace-street-mp4.sh --file <path-to-mp4> [flags]
#
# Flags:
#   --file <path>   (required) local mp4 to upload
#   --stack <name>  CloudFormation stack (default: DemoNvrTest)
#   --region <r>    AWS region (default: ap-northeast-2)
#   --profile <p>   AWS profile (default: $AWS_PROFILE)
#   --skip-bak      do not keep /opt/samples/source.mp4.bak on the EC2
#   --skip-upload   reuse the object currently at s3://.../street.mp4 (skip aws s3 cp)
#   --yes           non-interactive (skip the versioning-disabled prompt)
#   --dry-run       print every AWS CLI / SSM call without executing
#   -h | --help     show this header

set -Eeuo pipefail

: "${AWS_PROFILE:?AWS_PROFILE required (aws sso login profile)}"
: "${AWS_REGION:=ap-northeast-2}"
export AWS_PROFILE AWS_REGION

# ── defaults ─────────────────────────────────────────────────────────
FILE=""
STACK="DemoNvrTest"
REGION="$AWS_REGION"
PROFILE="$AWS_PROFILE"
SKIP_BAK=0
SKIP_UPLOAD=0
ASSUME_YES=0
DRY_RUN=0

# Dashboard bucket from the CDK DemoDashboard stack output.
: "${DASHBOARD_BUCKET:?DASHBOARD_BUCKET required (e.g. demo-dashboard-<account>-<region>)}"
S3_BUCKET="$DASHBOARD_BUCKET"
S3_KEY="assets/prerecorded/street.mp4"

CCTV_PRIVATE_IP=""
CCTV_INSTANCE_ID=""

# ── flag parser ──────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    --file)     FILE="$2"; shift 2;;
    --stack)    STACK="$2"; shift 2;;
    --region)   REGION="$2"; shift 2;;
    --profile)  PROFILE="$2"; shift 2;;
    --skip-bak)    SKIP_BAK=1; shift;;
    --skip-upload) SKIP_UPLOAD=1; shift;;
    --yes)      ASSUME_YES=1; shift;;
    --dry-run)  DRY_RUN=1; shift;;
    -h|--help)  sed -n '1,24p' "$0"; exit 0;;
    *) echo "Unknown flag: $1" >&2; exit 2;;
  esac
done

export AWS_PROFILE="$PROFILE"
export AWS_REGION="$REGION"

if [[ -z "$FILE" ]]; then
  echo "error: --file is required. See --help." >&2
  exit 2
fi

# ── helpers ──────────────────────────────────────────────────────────
run() {
  # run the given command, or print it under --dry-run
  if [[ "$DRY_RUN" == "1" ]]; then
    printf 'DRY-RUN ▸'
    printf ' %q' "$@"
    printf '\n'
  else
    "$@"
  fi
}

die() {
  echo "error: $*" >&2
  exit 1
}

# ── stages (stubs, filled in by later tasks) ─────────────────────────
preflight_local() {
  echo "▸ preflight: local source"
  [[ -f "$FILE" ]] || die "--file does not exist: $FILE"

  local size_bytes
  size_bytes=$(stat -f%z "$FILE" 2>/dev/null || stat -c%s "$FILE")
  if (( size_bytes < 1073741824 )); then
    echo "  warn: file is <1 GiB ($size_bytes bytes); is this really the full-length street footage?"
  fi

  command -v ffprobe >/dev/null || die "ffprobe not installed (brew install ffmpeg)"

  local probe
  probe=$(ffprobe -v error -select_streams v:0 \
    -show_entries stream=codec_name,width,height,r_frame_rate \
    -of default=nw=1 "$FILE")
  echo "$probe" | sed 's/^/  /'

  grep -q '^codec_name=h264$'    <<<"$probe" || die "source is not h264"
  grep -q '^width=1920$'         <<<"$probe" || die "source width != 1920"
  grep -q '^height=1080$'        <<<"$probe" || die "source height != 1080"
  grep -q '^r_frame_rate=30/1$'  <<<"$probe" || die "source frame rate != 30/1"

  echo "  ok: $size_bytes bytes, h264/1920x1080/30fps"
}
preflight_s3() {
  echo "▸ preflight: s3 versioning"
  local status
  status=$(aws s3api get-bucket-versioning --bucket "$S3_BUCKET" \
    --query 'Status' --output text 2>/dev/null || echo "Unknown")

  echo "  bucket=$S3_BUCKET status=$status"

  if [[ "$status" != "Enabled" ]]; then
    echo "  warn: S3 versioning is not Enabled — R2 rollback path unavailable."
    echo "        R1 (EC2-side source.mp4.bak) will still protect this demo."
    if [[ "$ASSUME_YES" != "1" && "$DRY_RUN" != "1" ]]; then
      read -r -p "  continue? [y/N] " answer
      [[ "$answer" == "y" || "$answer" == "Y" ]] || die "aborted by operator"
    fi
  fi
}
upload_s3() {
  echo "▸ s3 upload"
  if [[ "$SKIP_UPLOAD" == "1" ]]; then
    echo "  skipped (--skip-upload): assuming s3://$S3_BUCKET/$S3_KEY is already current"
    return
  fi
  local size_bytes
  size_bytes=$(stat -f%z "$FILE" 2>/dev/null || stat -c%s "$FILE")
  echo "  $FILE ($size_bytes bytes) → s3://$S3_BUCKET/$S3_KEY"

  run aws s3 cp "$FILE" "s3://$S3_BUCKET/$S3_KEY" \
    --expected-size "$size_bytes" \
    --only-show-errors

  echo "  ok: uploaded"
}
resolve_instance() {
  echo "▸ resolve CctvStreet instance"

  CCTV_PRIVATE_IP=$(aws cloudformation describe-stacks \
    --stack-name "$STACK" \
    --query "Stacks[0].Outputs[?OutputKey=='CctvStreetPrivateIp'].OutputValue" \
    --output text)
  [[ -n "$CCTV_PRIVATE_IP" && "$CCTV_PRIVATE_IP" != "None" ]] \
    || die "stack $STACK has no CctvStreetPrivateIp output"

  CCTV_INSTANCE_ID=$(aws ec2 describe-instances \
    --filters "Name=private-ip-address,Values=$CCTV_PRIVATE_IP" \
              "Name=instance-state-name,Values=running" \
    --query "Reservations[0].Instances[0].InstanceId" \
    --output text)
  [[ -n "$CCTV_INSTANCE_ID" && "$CCTV_INSTANCE_ID" != "None" ]] \
    || die "no running instance at private ip $CCTV_PRIVATE_IP"

  echo "  ip=$CCTV_PRIVATE_IP id=$CCTV_INSTANCE_ID"

  # Confirm SSM agent is reachable so run_ssm_swap won't hang.
  local ping_status
  ping_status=$(aws ssm describe-instance-information \
    --filters "Key=InstanceIds,Values=$CCTV_INSTANCE_ID" \
    --query "InstanceInformationList[0].PingStatus" --output text)
  [[ "$ping_status" == "Online" ]] \
    || die "SSM ping status is '$ping_status' (expected Online)"

  echo "  ssm: Online"
}
run_ssm_swap() {
  echo "▸ ssm send-command: swap source.mp4 on $CCTV_INSTANCE_ID"

  local bak_block=""
  if [[ "$SKIP_BAK" != "1" ]]; then
    # Refresh /opt/samples/source.mp4.bak (overwrite any prior bak first so
    # we don't briefly need 3× the disk).
    bak_block=$'\nrm -f /opt/samples/source.mp4.bak\ncp /opt/samples/source.mp4 /opt/samples/source.mp4.bak'
  fi

  # Payload runs on the EC2. Keep it small + idempotent.
  local payload
  payload=$(cat <<EOF
#!/usr/bin/env bash
set -euxo pipefail
# 1. require at least ~8 GiB free for the staging file
df -B1 --output=avail /opt/samples | tail -1 | awk '\$1 < 8000000000 { exit 1 }'
${bak_block}
# 2. download new file to staging path
aws s3 cp s3://$S3_BUCKET/$S3_KEY /opt/samples/source.mp4.new
# 3. contract-check the new file before touching the live one
ffprobe -v error -select_streams v:0 \\
  -show_entries stream=codec_name,width,height \\
  -of default=nw=1 /opt/samples/source.mp4.new | tee /tmp/source-probe.txt
grep -q 'codec_name=h264'  /tmp/source-probe.txt
grep -q 'width=1920'       /tmp/source-probe.txt
grep -q 'height=1080'      /tmp/source-probe.txt
# 4. atomic swap + restart ffmpeg loop
mv /opt/samples/source.mp4.new /opt/samples/source.mp4
systemctl restart rtsp-loop
sleep 3
systemctl is-active rtsp-loop
EOF
)

  local cmd_id
  if [[ "$DRY_RUN" == "1" ]]; then
    echo "DRY-RUN ▸ aws ssm send-command on $CCTV_INSTANCE_ID with payload:"
    printf '%s\n' "$payload" | sed 's/^/    | /'
    return
  fi

  # Use --cli-input-json (not the "commands=[...]" shorthand) so AWS CLI
  # parses the JSON and delivers real newlines to the remote shell. The
  # shorthand mangles \n escapes and collapses the payload onto one line.
  local input_json
  input_json=$(mktemp -t replace-street-mp4.XXXXXX.json)
  trap 'rm -f "$input_json"' RETURN
  jq -n \
    --arg iid "$CCTV_INSTANCE_ID" \
    --arg cmt "replace-street-mp4.sh" \
    --arg body "$payload" \
    '{InstanceIds:[$iid], DocumentName:"AWS-RunShellScript",
      Comment:$cmt, TimeoutSeconds:600,
      Parameters:{commands:[$body]}}' > "$input_json"

  cmd_id=$(aws ssm send-command \
    --cli-input-json "file://$input_json" \
    --query "Command.CommandId" --output text)
  echo "  command-id=$cmd_id — polling"

  # Poll until terminal status or 10 min timeout.
  local deadline=$(( $(date +%s) + 600 ))
  local status=""
  while (( $(date +%s) < deadline )); do
    status=$(aws ssm get-command-invocation \
      --command-id "$cmd_id" --instance-id "$CCTV_INSTANCE_ID" \
      --query "Status" --output text 2>/dev/null || echo "Pending")
    case "$status" in
      Success|Failed|Cancelled|TimedOut) break ;;
    esac
    sleep 5
  done

  local stdout stderr
  stdout=$(aws ssm get-command-invocation \
    --command-id "$cmd_id" --instance-id "$CCTV_INSTANCE_ID" \
    --query "StandardOutputContent" --output text)
  stderr=$(aws ssm get-command-invocation \
    --command-id "$cmd_id" --instance-id "$CCTV_INSTANCE_ID" \
    --query "StandardErrorContent" --output text)

  echo "---- ssm stdout ----"
  printf '%s\n' "$stdout" | tail -n 40
  if [[ -n "$stderr" && "$stderr" != "None" ]]; then
    echo "---- ssm stderr ----"
    printf '%s\n' "$stderr" | tail -n 40
  fi
  echo "--------------------"

  [[ "$status" == "Success" ]] || die "ssm command ended in status: $status"
  echo "  ok: swap applied"
}
verify_rtsp() {
  echo "▸ verify: RTSP /street"

  local payload
  payload=$(cat <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
ffprobe -rtsp_transport tcp \
  -show_entries stream=codec_name,width,height,r_frame_rate \
  -of default=nw=1 -v error \
  rtsp://127.0.0.1:8554/street
EOF
)

  if [[ "$DRY_RUN" == "1" ]]; then
    echo "DRY-RUN ▸ aws ssm send-command (ffprobe rtsp://127.0.0.1:8554/street)"
    return
  fi

  local cmd_id status stdout
  local input_json
  input_json=$(mktemp -t replace-street-mp4-verify.XXXXXX.json)
  trap 'rm -f "$input_json"' RETURN
  jq -n \
    --arg iid "$CCTV_INSTANCE_ID" \
    --arg cmt "replace-street-mp4.sh verify" \
    --arg body "$payload" \
    '{InstanceIds:[$iid], DocumentName:"AWS-RunShellScript",
      Comment:$cmt, TimeoutSeconds:120,
      Parameters:{commands:[$body]}}' > "$input_json"

  cmd_id=$(aws ssm send-command \
    --cli-input-json "file://$input_json" \
    --query "Command.CommandId" --output text)

  local deadline=$(( $(date +%s) + 120 ))
  status=""
  while (( $(date +%s) < deadline )); do
    status=$(aws ssm get-command-invocation \
      --command-id "$cmd_id" --instance-id "$CCTV_INSTANCE_ID" \
      --query "Status" --output text 2>/dev/null || echo "Pending")
    case "$status" in
      Success|Failed|Cancelled|TimedOut) break ;;
    esac
    sleep 3
  done

  stdout=$(aws ssm get-command-invocation \
    --command-id "$cmd_id" --instance-id "$CCTV_INSTANCE_ID" \
    --query "StandardOutputContent" --output text)

  echo "$stdout" | sed 's/^/  /'

  # rtsp-loop.sh transcodes 1920x1080/30fps source → 1280x720/15fps RTSP
  # output (see nvr_test_stack.py rtsp-loop.sh `-vf scale=1280:720,fps=15`).
  # Verify against the RTSP contract, not the source file contract.
  [[ "$status" == "Success" ]]                        || die "rtsp verify ended in $status"
  grep -q '^codec_name=h264$'    <<<"$stdout" || die "rtsp codec mismatch"
  grep -q '^width=1280$'         <<<"$stdout" || die "rtsp width mismatch"
  grep -q '^height=720$'         <<<"$stdout" || die "rtsp height mismatch"

  echo "  ok: rtsp://$CCTV_PRIVATE_IP:8554/street is healthy"
}

main() {
  preflight_local
  preflight_s3
  upload_s3
  resolve_instance
  run_ssm_swap
  verify_rtsp
  echo "✓ street mp4 swap complete"
}

main
