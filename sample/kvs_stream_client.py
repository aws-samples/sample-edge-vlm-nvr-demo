#!/usr/bin/env python3
"""Fragment-level KVS streaming client with IoT Core detection trigger.

MKV 파일을 클러스터(fragment) 단위로 KVS PutMedia HTTP API에 직접 전송.
EBML Cluster 헤더를 스캔해 N번째 fragment에서 IoT Core 이벤트를 발행.

전제: 입력 파일은 fall-detect-kvs.mkv처럼 파일 모드로 생성된 MKV여야 함.
(ffmpeg pipe 모드는 B-frame / audio interleave로 인해 sub-second cluster 경계를 만들어
KVS가 FRAGMENT_TIMECODE_LESSER_THAN_PREVIOUS 오류를 낸다. 파일 모드 MKV는 정확히
1-second cluster 경계를 가짐.)

기존 -re ffmpeg 방식을 제거하고 Python에서 cluster timecode 기반으로 직접 페이싱.

Requirements:
    pip install boto3 requests

Usage:
    python kvs_stream_client.py
    python kvs_stream_client.py --stream demo-cam-01 --detect-offset 40
    python kvs_stream_client.py --loops 3
"""
import hashlib
import hmac
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import boto3
import requests

# ---------------------------------------------------------------------------
# MKV EBML element IDs
# ---------------------------------------------------------------------------
_CLUSTER_ID = b"\x1f\x43\xb6\x75"

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_VIDEO = os.path.join(_HERE, "video", "fall-detect-kvs.mkv")
DEFAULT_STREAM = "demo-cam-01"
DEFAULT_CAMERA = "cam-01"
DEFAULT_PROFILE = os.environ.get("AWS_PROFILE", "default")
DEFAULT_REGION = "ap-northeast-2"
# MKV 파일 모드 클러스터는 정확히 1-second 경계. detect_offset=40 → 40초째 IoT 이벤트.
DEFAULT_DETECT_OFFSET = 40


# ---------------------------------------------------------------------------
# SigV4 signing for KVS PutMedia — UNSIGNED-PAYLOAD (streaming body)
# ---------------------------------------------------------------------------
def _hmac_sha256(key: bytes, data: str) -> bytes:
    return hmac.new(key, data.encode(), hashlib.sha256).digest()


def _sign_putmedia(url: str, stream_name: str, start_ts: float,
                   creds, region: str) -> dict:
    """SigV4-signed headers for a KVS PutMedia streaming POST request."""
    now = datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    parsed = urlparse(url)
    host = parsed.netloc
    path = parsed.path or "/"

    h = {
        "content-type": "application/x-amz-kinesis-video-stream",
        "host": host,
        "x-amz-content-sha256": "UNSIGNED-PAYLOAD",
        "x-amz-date": amz_date,
        "x-amzn-fragment-timecode-type": "RELATIVE",
        "x-amzn-producer-start-timestamp": f"{start_ts:.3f}",
        "x-amzn-stream-name": stream_name,
    }
    if creds.token:
        h["x-amz-security-token"] = creds.token

    canonical_headers = "".join(f"{k}:{h[k]}\n" for k in sorted(h))
    signed_headers = ";".join(sorted(h))

    canonical_request = "\n".join([
        "POST", path, "",
        canonical_headers, signed_headers,
        "UNSIGNED-PAYLOAD",
    ])

    credential_scope = f"{date_stamp}/{region}/kinesisvideo/aws4_request"
    string_to_sign = "\n".join([
        "AWS4-HMAC-SHA256", amz_date, credential_scope,
        hashlib.sha256(canonical_request.encode()).hexdigest(),
    ])

    signing_key = _hmac_sha256(
        _hmac_sha256(
            _hmac_sha256(
                _hmac_sha256(("AWS4" + creds.secret_key).encode(), date_stamp),
                region,
            ),
            "kinesisvideo",
        ),
        "aws4_request",
    )
    signature = hmac.new(signing_key, string_to_sign.encode(), hashlib.sha256).hexdigest()

    h["authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={creds.access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return h


# ---------------------------------------------------------------------------
# MKV cluster parser and real-time stream generator
# ---------------------------------------------------------------------------
def _read_vint(data: bytes, pos: int) -> tuple[int, int]:
    """Parse EBML variable-length integer. Returns (byte_length, value)."""
    if pos >= len(data):
        return 1, 0
    b = data[pos]
    if b >= 0x80:
        return 1, b & 0x7F
    elif b >= 0x40:
        return 2, ((b & 0x3F) << 8) | (data[pos + 1] if pos + 1 < len(data) else 0)
    elif b >= 0x20:
        return 3, ((b & 0x1F) << 16) | ((data[pos + 1] if pos + 1 < len(data) else 0) << 8) | (data[pos + 2] if pos + 2 < len(data) else 0)
    elif b >= 0x10:
        return 4, ((b & 0x0F) << 24) | ((data[pos + 1] if pos + 1 < len(data) else 0) << 16) | ((data[pos + 2] if pos + 2 < len(data) else 0) << 8) | (data[pos + 3] if pos + 3 < len(data) else 0)
    return 1, 0


def _parse_mkv_clusters(data: bytes) -> list[tuple[int, int]]:
    """Return list of (byte_offset, timecode_ms) for every cluster in an MKV file.

    Each MKV cluster = one KVS fragment when the file was created in file mode
    (not pipe mode) with -cluster_time_limit 1000, yielding exact 1-second boundaries.
    """
    clusters = []
    pos = 0
    while pos < len(data):
        idx = data.find(_CLUSTER_ID, pos)
        if idx == -1:
            break
        i = idx + 4  # skip cluster element ID
        if i >= len(data):
            break
        vl, _ = _read_vint(data, i)
        i += vl  # skip cluster size VINT

        # Scan cluster body for the Timecode element (0xE7)
        limit = min(idx + 100, len(data))
        while i < limit:
            elem = data[i]
            if elem == 0xE7:  # Timecode
                i += 1
                if i >= len(data):
                    break
                sl, sz = _read_vint(data, i)
                i += sl
                if sz > 0 and i + sz <= len(data):
                    tc_ms = int.from_bytes(data[i:i + sz], "big")
                    clusters.append((idx, tc_ms))
                break
            elif elem in (0xBF, 0xAB):  # CRC-32 or PrevSize — skip
                i += 1
                if i >= len(data):
                    break
                sl, el_size = _read_vint(data, i)
                i += sl + el_size
            else:
                i += 1

        pos = idx + 4

    return clusters


def _mkv_realtime_stream(data: bytes, clusters: list[tuple[int, int]],
                         start_ts: float, detect_offset: int, on_detect):
    """Yield MKV bytes paced by cluster timecodes so producer_timestamps ≈ wall clock.

    Each cluster N is yielded when time.time() >= start_ts + timecode_ms/1000.
    This ensures KVS stores fragments with absolute producer_timestamps equal to
    the real wall-clock time at which the corresponding video was "captured".

    The EBML header + Segment info (before the first cluster) is sent immediately.
    """
    if not clusters:
        yield data
        return

    cluster_count = 0
    notified = False

    for i, (offset, timecode_ms) in enumerate(clusters):
        # Sleep until the target wall-clock time for this cluster
        target = start_ts + timecode_ms / 1000.0
        slack = target - time.time()
        if slack > 0:
            time.sleep(slack)

        cluster_count += 1
        if not notified and cluster_count >= detect_offset:
            notified = True
            threading.Thread(target=on_detect, args=(cluster_count,), daemon=True).start()

        # Slice: EBML header before cluster 0 is included in the first yield
        start_byte = 0 if i == 0 else offset
        end_byte = clusters[i + 1][0] if i + 1 < len(clusters) else len(data)
        yield data[start_byte:end_byte]


# ---------------------------------------------------------------------------
# AWS helpers
# ---------------------------------------------------------------------------
def _get_putmedia_url(stream_name: str, session, region: str) -> str:
    kvs = session.client("kinesisvideo", region_name=region)
    resp = kvs.get_data_endpoint(StreamName=stream_name, APIName="PUT_MEDIA")
    return f"{resp['DataEndpoint']}/putMedia"


def _get_iot_client(session, region: str):
    iot = session.client("iot", region_name=region)
    endpoint = iot.describe_endpoint(endpointType="iot:Data-ATS")
    return session.client(
        "iot-data",
        endpoint_url=f"https://{endpoint['endpointAddress']}",
    )


def _publish_detection(iot_client, stream_name: str, camera_id: str,
                       detected_at: datetime, fragment_num: int) -> None:
    payload = {
        "event_type": "fall_detected",
        "camera_id": camera_id,
        "stream_name": stream_name,
        "detected_at": detected_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "edge_metadata": {
            "confidence": 0.91,
            "trigger": "sample-client",
            "fragment_number": fragment_num,
        },
    }
    topic = "demo/nvr/demo-nvr-01/event"
    ts = detected_at.strftime("%H:%M:%S")
    print(f"  [{ts}] >>> IoT → {topic}  (fragment #{fragment_num})", flush=True)
    print(json.dumps(payload, indent=6), flush=True)
    iot_client.publish(topic=topic, payload=json.dumps(payload).encode())
    print(f"  [{ts}] >>> Published.", flush=True)


# ---------------------------------------------------------------------------
# Main streaming loop
# ---------------------------------------------------------------------------
def run(stream_name: str, video_path: str, camera_id: str,
        detect_offset: int, loops: int, session, region: str, creds) -> None:
    iot_client = _get_iot_client(session, region)

    print("Resolving KVS PutMedia endpoint...", flush=True)
    put_media_url = _get_putmedia_url(stream_name, session, region)

    # Read MKV file and pre-parse cluster positions once
    print(f"Loading MKV: {video_path}", flush=True)
    with open(video_path, "rb") as f:
        mkv_data = f.read()
    clusters = _parse_mkv_clusters(mkv_data)

    if not clusters:
        print("ERROR: No MKV clusters found in video file.", file=sys.stderr)
        sys.exit(1)

    duration_s = clusters[-1][1] / 1000.0
    print("\nFragment-level KVS stream client ready.")
    print(f"  Video         : {video_path}")
    print(f"  Clusters      : {len(clusters)} (duration ≈ {duration_s:.1f}s)")
    print(f"  Stream        : {stream_name}")
    print(f"  PutMedia URL  : {put_media_url}")
    print(f"  Detect offset : fragment #{detect_offset} (≈ {detect_offset}s)")
    print(f"  Loops         : {'infinite' if loops == 0 else loops}")
    print("Press Ctrl+C to stop.\n", flush=True)

    iteration = 0
    while loops == 0 or iteration < loops:
        iteration += 1
        suffix = f"/{loops}" if loops else ""
        print(f"--- Loop {iteration}{suffix} ---", flush=True)

        loop_start = time.time()

        def on_detect(fragment_num: int) -> None:
            # detected_at = actual wall clock time = loop_start + fragment timecode.
            # With 1-second clusters: fragment_num ≈ seconds elapsed, so
            # detected_at ≈ loop_start + fragment_num seconds.
            detected_at = datetime.now(tz=timezone.utc)
            _publish_detection(iot_client, stream_name, camera_id, detected_at, fragment_num)

        headers = _sign_putmedia(put_media_url, stream_name, loop_start, creds, region)

        print("  [cluster=0]  Streaming started", flush=True)
        print(f"  [cluster≥{detect_offset}] IoT event fires (≈{detect_offset}s)", flush=True)

        _post_result: dict = {}

        def _post_worker() -> None:
            try:
                resp = requests.post(
                    put_media_url,
                    headers=headers,
                    data=_mkv_realtime_stream(
                        mkv_data, clusters, loop_start, detect_offset, on_detect
                    ),
                    stream=True,
                    timeout=(10, None),
                )
                _post_result["status"] = resp.status_code
                _post_result["ok"] = resp.ok
                if not resp.ok:
                    _post_result["text"] = resp.text[:300]
                # Drain ACK response so urllib3 releases the connection cleanly
                try:
                    for _ in resp.iter_content(chunk_size=4096):
                        pass
                except Exception:
                    pass
            except Exception as exc:
                _post_result["error"] = str(exc)

        post_thread = threading.Thread(target=_post_worker, daemon=True)
        post_thread.start()

        # Wait for all clusters to be sent (real-time pace ≈ duration_s seconds)
        post_thread.join(timeout=duration_s + 30)

        status = _post_result.get("status")
        if status and not _post_result.get("ok", True):
            print(
                f"  [warn] PutMedia HTTP {status}: "
                f"{_post_result.get('text', '')}",
                file=sys.stderr,
            )
        elif "error" in _post_result:
            print(f"  [error] {_post_result['error']}", file=sys.stderr)

        elapsed = time.time() - loop_start
        print(f"  Loop {iteration} complete ({elapsed:.1f}s)\n", flush=True)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description=(
            "Stream MKV to KVS cluster by cluster via PutMedia, "
            "and send an IoT Core detection event at a specified cluster offset."
        )
    )
    parser.add_argument(
        "--stream", default=DEFAULT_STREAM,
        help=f"KVS stream name (default: {DEFAULT_STREAM})",
    )
    parser.add_argument(
        "--camera", default=DEFAULT_CAMERA,
        help=f"Camera ID in IoT event payload (default: {DEFAULT_CAMERA})",
    )
    parser.add_argument(
        "--video", default=DEFAULT_VIDEO,
        help="Path to MKV file (default: sample/video/fall-detect-kvs.mkv)",
    )
    parser.add_argument(
        "--detect-offset", type=int, default=DEFAULT_DETECT_OFFSET, metavar="N",
        help=f"Cluster number to trigger IoT event (default: {DEFAULT_DETECT_OFFSET}, ≈{DEFAULT_DETECT_OFFSET}s)",
    )
    parser.add_argument(
        "--loops", type=int, default=0,
        help="Number of loops, 0=infinite (default: 0)",
    )
    parser.add_argument("--profile", default=DEFAULT_PROFILE)
    parser.add_argument("--region", default=DEFAULT_REGION)
    args = parser.parse_args()

    if not os.path.exists(args.video):
        print(f"ERROR: Video file not found: {args.video}", file=sys.stderr)
        sys.exit(1)

    print(f"Resolving AWS credentials (profile: {args.profile})...", flush=True)
    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    creds = session.get_credentials().get_frozen_credentials()

    try:
        run(
            stream_name=args.stream,
            video_path=args.video,
            camera_id=args.camera,
            detect_offset=args.detect_offset,
            loops=args.loops,
            session=session,
            region=args.region,
            creds=creds,
        )
    except KeyboardInterrupt:
        print("\nStopped by user.")


if __name__ == "__main__":
    main()
