"""Cameras API.

GET /cameras
  -> [{stream_name, stream_arn, status, creation_time}]

GET /cameras/{stream_name}/hls?mode=LIVE|ON_DEMAND|LIVE_REPLAY
GET /cameras/{stream_name}/hls?mode=clip&start=<iso>&end=<iso>
  -> {url, expires_in_seconds}

Uses KVS ListStreams + GetHLSStreamingSessionURL.
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime

import boto3

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

AWS_REGION = os.environ.get("AWS_REGION", "ap-northeast-2")
STREAM_PREFIX = os.environ.get("STREAM_PREFIX", "demo-nvr-")
HLS_EXPIRES_IN = int(os.environ.get("HLS_EXPIRES_IN_SECONDS", "300"))

_kvs = None
_archived_media = {}
_list_fragments_clients = {}


def _get_kvs():
    global _kvs
    if _kvs is None:
        _kvs = boto3.client("kinesisvideo", region_name=AWS_REGION)
    return _kvs


def _get_archived_media_client(stream_arn: str):
    if stream_arn in _archived_media:
        return _archived_media[stream_arn]
    endpoint_resp = _get_kvs().get_data_endpoint(
        StreamARN=stream_arn, APIName="GET_HLS_STREAMING_SESSION_URL"
    )
    endpoint = endpoint_resp["DataEndpoint"]
    client = boto3.client(
        "kinesis-video-archived-media",
        endpoint_url=endpoint,
        region_name=AWS_REGION,
    )
    _archived_media[stream_arn] = client
    return client


def _get_list_fragments_client(stream_arn: str):
    if stream_arn in _list_fragments_clients:
        return _list_fragments_clients[stream_arn]
    endpoint_resp = _get_kvs().get_data_endpoint(
        StreamARN=stream_arn, APIName="LIST_FRAGMENTS"
    )
    endpoint = endpoint_resp["DataEndpoint"]
    client = boto3.client(
        "kinesis-video-archived-media",
        endpoint_url=endpoint,
        region_name=AWS_REGION,
    )
    _list_fragments_clients[stream_arn] = client
    return client


def _latest_fragment_timestamp(stream_arn: str, stream_name: str) -> float | None:
    """최근 60s 내 가장 최신 fragment의 server timestamp(epoch seconds) 반환."""
    try:
        client = _get_list_fragments_client(stream_arn)
        now = time.time()
        resp = client.list_fragments(
            StreamName=stream_name,
            MaxResults=10,
            FragmentSelector={
                "FragmentSelectorType": "SERVER_TIMESTAMP",
                "TimestampRange": {
                    "StartTimestamp": now - 60,
                    "EndTimestamp": now + 5,
                },
            },
        )
        fragments = resp.get("Fragments", [])
        if not fragments:
            return None
        # 가장 최신 fragment 의 server timestamp
        latest = max(fragments, key=lambda f: f["ServerTimestamp"])
        return latest["ServerTimestamp"].timestamp()
    except Exception:  # noqa: BLE001
        logger.exception("ListFragments failed for %s", stream_name)
        return None


def handler(event, _context):
    method = event.get("httpMethod", "GET")
    path = event.get("path", "/")
    path_params = event.get("pathParameters") or {}
    qs = event.get("queryStringParameters") or {}

    if method == "OPTIONS":
        return _response(204, "")

    if path == "/cameras":
        return _list_cameras()
    if path_params.get("stream_name") and path.endswith("/hls"):
        mode = qs.get("mode", "LIVE")
        extra: dict | None = None
        if mode and mode.upper() == "CLIP":
            start = qs.get("start")
            end = qs.get("end")
            if not start or not end:
                return _response(
                    400,
                    {"error": "mode=clip requires both 'start' and 'end' query params (ISO 8601)"},
                )
            extra = {"start": start, "end": end}
        return _get_hls(path_params["stream_name"], mode, extra=extra)

    return _response(404, {"error": f"Unknown route {method} {path}"})


def _list_cameras():
    kvs = _get_kvs()
    paginator = kvs.get_paginator("list_streams")
    streams = []
    for page in paginator.paginate(
        StreamNameCondition={
            "ComparisonOperator": "BEGINS_WITH",
            "ComparisonValue": STREAM_PREFIX,
        }
    ):
        for s in page.get("StreamInfoList", []):
            streams.append(
                {
                    "stream_name": s["StreamName"],
                    "stream_arn": s["StreamARN"],
                    "status": s["Status"],
                    "creation_time": s["CreationTime"].isoformat(),
                    "data_retention_hours": s.get("DataRetentionInHours", 0),
                    "media_type": s.get("MediaType", ""),
                }
            )
    return _response(200, streams)


def _parse_iso8601(value: str) -> datetime:
    """ISO-8601 string ('...Z' 포함) → tz-aware datetime."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _get_hls(stream_name: str, mode: str, extra: dict | None = None):
    extra = extra or {}
    kvs = _get_kvs()
    describe = kvs.describe_stream(StreamName=stream_name)["StreamInfo"]
    stream_arn = describe["StreamARN"]
    client = _get_archived_media_client(stream_arn)

    mode = mode.upper()
    if mode not in ("LIVE", "LIVE_REPLAY", "ON_DEMAND", "CLIP"):
        mode = "LIVE"

    try:
        # LIVE 모드: HLS session 생성 시점부터만 fragment 노출 → 첫 프레임까지 5-10s
        #   지연 (검은 화면). 체감을 없애기 위해 LIVE 요청을 LIVE_REPLAY(30s ago)로
        #   자동 치환 — playlist에 바로 세그먼트가 있어 hls.js가 즉시 재생.
        # DiscontinuityMode=NEVER → ffmpeg loop 경계 discontinuity 마커 무시.
        kwargs = {
            "StreamName": stream_name,
            "DiscontinuityMode": "NEVER",
            "ContainerFormat": "FRAGMENTED_MP4",
            "Expires": HLS_EXPIRES_IN,
            "MaxMediaPlaylistFragmentResults": 20,
            # `#EXT-X-PROGRAM-DATE-TIME` manifest 태그를 강제로 포함 →
            # hls.js 가 frag.programDateTime 으로 노출 → 대시보드가
            # 영상 재생 시각을 wallclock 과 매핑(VideoClock sync) 가능.
            # 기본값 NEVER 면 PDT 가 없어 대시보드가 계속 sync:off 로 폴백.
            "DisplayFragmentTimestamp": "ALWAYS",
        }
        if mode == "CLIP":
            # ON_DEMAND playback bounded by [start, end] window.
            # SERVER_TIMESTAMP 사용 — KVS 에 fragment 가 도달한 wallclock 기준.
            try:
                start_dt = _parse_iso8601(extra["start"])
                end_dt = _parse_iso8601(extra["end"])
            except (KeyError, ValueError) as exc:
                return _response(
                    400,
                    {"error": f"invalid clip window: {exc}"},
                )
            kwargs.update({
                "PlaybackMode": "ON_DEMAND",
                "HLSFragmentSelector": {
                    "FragmentSelectorType": "SERVER_TIMESTAMP",
                    "TimestampRange": {
                        "StartTimestamp": start_dt.timestamp(),
                        "EndTimestamp": end_dt.timestamp(),
                    },
                },
                "MaxMediaPlaylistFragmentResults": 30,
            })
        elif mode == "LIVE":
            # 실제 KVS 에 저장된 가장 최신 fragment 의 server timestamp 에서 시작
            # → LIVE session 의 "첫 fragment 쓰기까지 대기" 지연 없이 즉시 재생.
            # fallback: 최근 fragment를 못 찾으면 10초 전으로.
            latest = _latest_fragment_timestamp(stream_arn, stream_name)
            # 약간 여유(2s) 두고 시작 — 그 fragment 자체까지 플레이리스트 포함
            start = (latest - 2) if latest else (time.time() - 10)
            kwargs.update({
                "PlaybackMode": "LIVE_REPLAY",
                "HLSFragmentSelector": {
                    "FragmentSelectorType": "SERVER_TIMESTAMP",
                    "TimestampRange": {"StartTimestamp": start},
                },
            })
        else:
            kwargs.update({
                "PlaybackMode": mode,
                "HLSFragmentSelector": {
                    "FragmentSelectorType": "SERVER_TIMESTAMP"
                },
            })
        resp = client.get_hls_streaming_session_url(**kwargs)
    except client.exceptions.ResourceNotFoundException:
        return _response(404, {"error": f"stream not found: {stream_name}"})
    except Exception:  # noqa: BLE001
        logger.exception("GetHLS failed")
        return _response(500, {"error": "internal error"})  # no raw exception to client

    # CLIP 은 lowercase 로 반환 — dashboard 가 mode=clip session 임을 인식.
    response_mode = "clip" if mode == "CLIP" else mode
    return _response(
        200,
        {
            "stream_name": stream_name,
            "mode": response_mode,
            "url": resp["HLSStreamingSessionURL"],
            "expires_in_seconds": HLS_EXPIRES_IN,
            "issued_at": int(time.time()),
        },
    )


def _response(status: int, body):
    if body == "":
        payload = ""
    else:
        payload = json.dumps(body, default=str)
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET,OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type,Authorization",
        },
        "body": payload,
    }
