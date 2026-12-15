#!/usr/bin/env bash
# KVS 스트림 클라이언트 — C++ Producer SDK 사용
# kvssink_gstreamer_sample 로 fall-detect.mp4 를 demo-cam-01 에 반복 업로드
#
# Usage:
#   ./sample/run_kvs_stream.sh                    # 무한 루프
#   ./sample/run_kvs_stream.sh demo-cam-02 3      # 스트림명, 반복 횟수 지정
#   ./sample/run_kvs_stream.sh demo-cam-01 0      # 0 = 무한

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SDK_DIR="${REPO_ROOT}/amazon-kinesis-video-streams-producer-sdk-cpp"
BUILD_DIR="${SDK_DIR}/build"
BINARY="${BUILD_DIR}/kvssink_gstreamer_sample"
VIDEO="${SCRIPT_DIR}/video/fall-detect.mp4"

STREAM_NAME="${1:-demo-cam-01}"
LOOPS="${2:-0}"  # 0 = 무한

# ── 빌드 확인 ──────────────────────────────────────────────────────────────
if [[ ! -f "${BINARY}" ]]; then
    echo "[ERROR] 바이너리 없음: ${BINARY}"
    echo "        빌드하려면: cd ${BUILD_DIR} && cmake .. && make kvssink_gstreamer_sample"
    exit 1
fi

if [[ ! -f "${VIDEO}" ]]; then
    echo "[ERROR] 영상 파일 없음: ${VIDEO}"
    exit 1
fi

# ── AWS 자격증명 (환경 변수 없으면 boto3 로 추출) ──────────────────────────
if [[ -z "${AWS_ACCESS_KEY_ID:-}" ]]; then
    : "${AWS_PROFILE:?AWS_PROFILE required when AWS_ACCESS_KEY_ID is not set}"
    eval "$(python3 -c "
import os
import boto3
session = boto3.Session(profile_name=os.environ['AWS_PROFILE'], region_name='ap-northeast-2')
c = session.get_credentials().get_frozen_credentials()
print(f'export AWS_ACCESS_KEY_ID={c.access_key}')
print(f'export AWS_SECRET_ACCESS_KEY={c.secret_key}')
if c.token:
    print(f'export AWS_SESSION_TOKEN={c.token}')
")"
    echo "[INFO] AWS 자격증명 로드 완료 (profile: ${AWS_PROFILE})"
fi

export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-ap-northeast-2}"

# ── GStreamer 플러그인 경로 ──────────────────────────────────────────────────
export GST_PLUGIN_PATH="${BUILD_DIR}:${GST_PLUGIN_PATH:-}"
# kvssink 로그 설정 (kvs_log_configuration 파일 참조)
export KVS_LOG_LEVEL="${KVS_LOG_LEVEL:-WARN}"

echo "=================================================="
echo "  KVS 스트리밍 클라이언트 (C++ Producer SDK)"
echo "  스트림   : ${STREAM_NAME}"
echo "  영상     : ${VIDEO}"
echo "  반복     : $([ "${LOOPS}" -eq 0 ] && echo '무한' || echo "${LOOPS}회")"
echo "  리전     : ${AWS_DEFAULT_REGION}"
echo "  CTRL+C 로 종료"
echo "=================================================="

iteration=0
while true; do
    iteration=$((iteration + 1))
    suffix="$([ "${LOOPS}" -ne 0 ] && echo "/${LOOPS}" || echo "")"
    echo ""
    echo "--- Loop ${iteration}${suffix} ---"

    # kvssink_gstreamer_sample 은 FILE_SOURCE 모드에서 파일을 한 번 업로드 후 종료
    # 반복 업로드를 위해 쉘 루프로 감쌈
    cd "${SDK_DIR}"
    "${BINARY}" "${STREAM_NAME}" "${VIDEO}" || true

    if [[ "${LOOPS}" -ne 0 && "${iteration}" -ge "${LOOPS}" ]]; then
        echo ""
        echo "--- ${LOOPS}회 완료, 종료 ---"
        break
    fi
done
