#!/usr/bin/env python3
"""GetMedia+remux vs GetClip 속도 벤치마크.

실시간 영상이 스트리밍 중인 KVS 스트림에서 동일 시간 구간을 두 API로
각각 조회해 총 소요 시간(수신 + 변환 포함)을 비교한다.

Usage:
    # 다른 터미널에서 영상 스트리밍 시작
    python sample/kvs_stream_client.py --loops 0

    # 벤치마크 실행
    python cloud/tools/benchmark_kvs.py
    python cloud/tools/benchmark_kvs.py --runs 10 --pre-seconds 10
"""
import argparse
import os
import statistics
import subprocess
import time
from datetime import datetime, timedelta, timezone

import boto3

DEFAULT_STREAM = "demo-cam-01"
DEFAULT_PROFILE = os.environ.get("AWS_PROFILE", "default")
DEFAULT_REGION = "ap-northeast-2"
DEFAULT_PRE_SECONDS = 10
DEFAULT_RUNS = 5


# ─────────────────────────────────────────────
# KVS 공통
# ─────────────────────────────────────────────
def _endpoint(stream_name: str, api_name: str, session, region: str) -> str:
    kvs = session.client("kinesisvideo", region_name=region)
    return kvs.get_data_endpoint(StreamName=stream_name, APIName=api_name)["DataEndpoint"]


# ─────────────────────────────────────────────
# GetMedia + ffmpeg remux
# ─────────────────────────────────────────────
def measure_getmedia(stream_name, start_ts, pre_seconds, session, region):
    t0 = time.perf_counter()

    ep = _endpoint(stream_name, "GET_MEDIA", session, region)
    t_endpoint = time.perf_counter()

    client = session.client("kinesis-video-media", endpoint_url=ep, region_name=region)
    response = client.get_media(
        StreamName=stream_name,
        StartSelector={"StartSelectorType": "SERVER_TIMESTAMP", "StartTimestamp": start_ts},
    )

    # MKV 수신: pre_seconds * 500 KB/s 상한
    max_bytes = pre_seconds * 500 * 1024
    chunks, total = [], 0
    payload = response["Payload"]
    try:
        for chunk in payload.iter_chunks(chunk_size=64 * 1024):
            chunks.append(chunk)
            total += len(chunk)
            if total >= max_bytes:
                break
    finally:
        payload.close()

    mkv_bytes = b"".join(chunks)
    t_received = time.perf_counter()

    # MKV → MP4 remux (재인코딩 없음, -c copy)
    proc = subprocess.run(  # nosec B603 B607 -- dev benchmark tool; shell=False, fixed arg list
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-i", "pipe:0",
            "-c", "copy",
            "-f", "mp4",
            "-movflags", "frag_keyframe+empty_moov",
            "pipe:1",
        ],
        input=mkv_bytes,
        capture_output=True,
        timeout=30,
    )
    mp4_bytes = proc.stdout
    t1 = time.perf_counter()

    return {
        "ok": bool(mp4_bytes),
        "total":    round(t1         - t0,         3),
        "endpoint": round(t_endpoint - t0,         3),
        "receive":  round(t_received - t_endpoint, 3),
        "convert":  round(t1         - t_received, 3),
        "mkv_kb":   len(mkv_bytes) // 1024,
        "mp4_kb":   len(mp4_bytes) // 1024,
    }


# ─────────────────────────────────────────────
# GetClip (MP4 직접 반환)
# ─────────────────────────────────────────────
def measure_getclip(stream_name, start_ts, end_ts, session, region):
    t0 = time.perf_counter()

    ep = _endpoint(stream_name, "GET_CLIP", session, region)
    t_endpoint = time.perf_counter()

    client = session.client("kinesis-video-archived-media", endpoint_url=ep, region_name=region)
    response = client.get_clip(
        StreamName=stream_name,
        ClipFragmentSelector={
            "FragmentSelectorType": "SERVER_TIMESTAMP",
            "TimestampRange": {"StartTimestamp": start_ts, "EndTimestamp": end_ts},
        },
    )

    mp4_bytes = response["Payload"].read()
    t1 = time.perf_counter()

    return {
        "ok": bool(mp4_bytes),
        "total":    round(t1         - t0,         3),
        "endpoint": round(t_endpoint - t0,         3),
        "receive":  round(t1         - t_endpoint, 3),
        "mp4_kb":   len(mp4_bytes) // 1024,
    }


# ─────────────────────────────────────────────
# 벤치마크 루프
# ─────────────────────────────────────────────
def run_benchmark(stream_name, pre_seconds, runs, session, region):
    media_ok, clip_ok = [], []

    for i in range(runs):
        now      = datetime.now(timezone.utc)
        start_ts = now - timedelta(seconds=pre_seconds)

        print(f"\n[Run {i+1}/{runs}]  {start_ts.strftime('%H:%M:%S')} → {now.strftime('%H:%M:%S')} UTC")

        # ── GetMedia ──────────────────────────
        print("  GetMedia + remux  ", end="", flush=True)
        try:
            r = measure_getmedia(stream_name, start_ts, pre_seconds, session, region)
            tag = "✓" if r["ok"] else "✗ (empty)"
            print(
                f"{tag}  total={r['total']:.2f}s"
                f"  (endpoint={r['endpoint']:.2f}s"
                f"  recv={r['receive']:.2f}s"
                f"  conv={r['convert']:.2f}s)"
                f"  {r['mkv_kb']}KB→{r['mp4_kb']}KB"
            )
            if r["ok"]:
                media_ok.append(r)
        except Exception as e:
            print(f"ERROR: {e}")

        time.sleep(1)   # 동일 구간 재사용 방지

        # ── GetClip ───────────────────────────
        print("  GetClip           ", end="", flush=True)
        try:
            r = measure_getclip(stream_name, start_ts, now, session, region)
            tag = "✓" if r["ok"] else "✗ (empty)"
            print(
                f"{tag}  total={r['total']:.2f}s"
                f"  (endpoint={r['endpoint']:.2f}s"
                f"  recv={r['receive']:.2f}s)"
                f"  {r['mp4_kb']}KB"
            )
            if r["ok"]:
                clip_ok.append(r)
        except Exception as e:
            print(f"ERROR: {e}")

        if i < runs - 1:
            time.sleep(2)   # 다음 run 전 대기

    return media_ok, clip_ok


# ─────────────────────────────────────────────
# 결과 요약
# ─────────────────────────────────────────────
def print_summary(media_results, clip_results):
    sep = "─" * 52
    print(f"\n{'═'*52}")
    print("  벤치마크 결과 요약")
    print(f"{'═'*52}")

    def stats(vals):
        return (
            f"avg={statistics.mean(vals):.2f}s  "
            f"min={min(vals):.2f}s  "
            f"max={max(vals):.2f}s"
            + (f"  stdev={statistics.stdev(vals):.2f}s" if len(vals) > 1 else "")
        )

    if media_results:
        n = len(media_results)
        print(f"\n  GetMedia + remux  (n={n})")
        print(f"  {sep}")
        print(f"  전체   {stats([r['total']   for r in media_results])}")
        print(f"  수신   {stats([r['receive'] for r in media_results])}")
        print(f"  변환   {stats([r['convert'] for r in media_results])}")

    if clip_results:
        n = len(clip_results)
        print(f"\n  GetClip           (n={n})")
        print(f"  {sep}")
        print(f"  전체   {stats([r['total']   for r in clip_results])}")
        print(f"  수신   {stats([r['receive'] for r in clip_results])}")

    if media_results and clip_results:
        avg_media = statistics.mean(r["total"] for r in media_results)
        avg_clip  = statistics.mean(r["total"] for r in clip_results)
        diff      = abs(avg_media - avg_clip)
        winner    = "GetClip" if avg_clip < avg_media else "GetMedia+remux"
        print(f"\n  → {winner} 이 평균 {diff:.2f}s 빠름")

    print(f"{'═'*52}\n")


# ─────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="KVS GetMedia+remux vs GetClip 속도 비교"
    )
    parser.add_argument("--stream",      default=DEFAULT_STREAM)
    parser.add_argument("--pre-seconds", type=int, default=DEFAULT_PRE_SECONDS,
                        help=f"조회할 과거 구간(초) (기본: {DEFAULT_PRE_SECONDS})")
    parser.add_argument("--runs",        type=int, default=DEFAULT_RUNS,
                        help=f"반복 횟수 (기본: {DEFAULT_RUNS})")
    parser.add_argument("--profile",     default=DEFAULT_PROFILE)
    parser.add_argument("--region",      default=DEFAULT_REGION)
    args = parser.parse_args()

    print("KVS API 벤치마크")
    print(f"  스트림   : {args.stream}")
    print(f"  구간     : 현재 기준 {args.pre_seconds}초 이전")
    print(f"  반복     : {args.runs}회")
    print("\n※ 스트리밍 클라이언트가 실행 중이어야 합니다.")
    print("  ! python sample/kvs_stream_client.py --loops 0\n")

    session = boto3.Session(profile_name=args.profile, region_name=args.region)

    media_results, clip_results = run_benchmark(
        args.stream, args.pre_seconds, args.runs, session, args.region
    )
    print_summary(media_results, clip_results)


if __name__ == "__main__":
    main()
