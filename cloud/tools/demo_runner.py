#!/usr/bin/env python3
"""Demo runner: streams video to KVS, publishes IoT events every N seconds,
polls DynamoDB for inference results, and reports end-to-end latency.

Workflow:
  1. Start kvs_stream_client.py (infinite loop) in the background
  2. Every --interval seconds:
       a. Publish IoT zone_dwell event (detected_at = now)
       b. Poll demo-events DynamoDB table until result appears
       c. Report latency = t_result - t_publish
  3. Ctrl+C → print latency summary

Usage:
    python demo_runner.py
    python demo_runner.py --interval 30 --rounds 5
    python demo_runner.py --event-type zone_dwell --camera cam-02 --stream demo-street-recorded
"""
import argparse
import os
import json
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Key

_HERE = Path(__file__).parent
_ROOT = _HERE.parent.parent

DEFAULT_PROFILE = os.environ.get("AWS_PROFILE", "default")
DEFAULT_REGION = "ap-northeast-2"
DEFAULT_STREAM = "demo-cam-01"
DEFAULT_CAMERA = "cam-01"
DEFAULT_EVENT_TYPE = "zone_dwell"
DEFAULT_INTERVAL = 30       # seconds between IoT events
DEFAULT_ROUNDS = 0          # 0 = infinite
DEFAULT_POLL_TIMEOUT = 120  # max seconds to wait for DynamoDB result
DEFAULT_POLL_INTERVAL = 3   # DynamoDB poll cadence (seconds)


# ─────────────────────────────────────────────
# AWS helpers
# ─────────────────────────────────────────────

def _iot_client(session):
    iot = session.client("iot")
    ep = iot.describe_endpoint(endpointType="iot:Data-ATS")
    return session.client("iot-data", endpoint_url=f"https://{ep['endpointAddress']}")


def publish_event(iot, event_type: str, camera_id: str, stream_name: str) -> tuple[dict, float]:
    """Publish IoT event. Returns (payload, t_publish)."""
    t_publish = time.time()
    detected_iso = datetime.fromtimestamp(t_publish, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    payload = {
        "event_type": event_type,
        "camera_id": camera_id,
        "stream_name": stream_name,
        "detected_at": detected_iso,
        "edge_metadata": {"confidence": 0.91, "trigger": "demo-runner"},
    }
    iot.publish(topic="demo/nvr/demo-nvr-01/event", payload=json.dumps(payload).encode())
    return payload, t_publish


def poll_result(dynamodb, camera_id: str, after_iso: str,
                timeout: int, poll_interval: int) -> dict | None:
    """Poll demo-events table until a record newer than after_iso appears."""
    table = dynamodb.Table("demo-events")
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = table.query(
            KeyConditionExpression=(
                Key("camera_id").eq(camera_id) & Key("timestamp").gt(after_iso)
            ),
            Limit=1,
            ScanIndexForward=False,  # newest first
        )
        if resp["Items"]:
            return resp["Items"][0]
        time.sleep(poll_interval)
    return None


# ─────────────────────────────────────────────
# KVS stream subprocess
# ─────────────────────────────────────────────

def start_stream(stream_name: str, camera_id: str, profile: str, region: str):
    """Start kvs_stream_client.py as a background process (infinite loop, IoT disabled)."""
    video = _ROOT / "sample" / "video" / "fall-detect-kvs.mkv"
    script = _ROOT / "sample" / "kvs_stream_client.py"

    cmd = [
        sys.executable, str(script),
        "--stream", stream_name,
        "--camera", camera_id,
        "--video", str(video),
        "--loops", "0",            # infinite
        "--detect-offset", "9999", # suppress built-in IoT trigger
        "--profile", profile,
        "--region", region,
    ]
    print(f"[stream] Starting: {Path(script).name} --stream {stream_name}")
    # nosemgrep: dangerous-subprocess-use-audit -- dev orchestration tool; shell=False; fixed arg list (sys.executable + repo script + literal flags), no user shell string
    return subprocess.Popen(  # nosec B603 -- dev orchestration tool; shell=False, fixed arg list
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def _drain_stream_output(proc, prefix="[stream] "):
    """Non-blocking: read and print any pending stream output."""
    import select
    try:
        while True:
            r, _, _ = select.select([proc.stdout], [], [], 0)
            if not r:
                break
            line = proc.stdout.readline()
            if not line:
                break
            print(f"{prefix}{line.rstrip()}")
    except (OSError, ValueError):
        pass


# ─────────────────────────────────────────────
# Main loop
# ─────────────────────────────────────────────

def run(stream_name, camera_id, event_type, interval, rounds,
        poll_timeout, profile, region):
    session = boto3.Session(profile_name=profile, region_name=region)
    iot = _iot_client(session)
    dynamodb = session.resource("dynamodb")

    sep = "═" * 62
    print(f"\n{sep}")
    print("  Demo Runner")
    print(f"  Stream     : {stream_name}  Camera: {camera_id}")
    print(f"  Event type : {event_type}")
    print(f"  Interval   : {interval}s     Rounds: {'∞' if rounds == 0 else rounds}")
    print(f"  Poll limit : {poll_timeout}s")
    print(f"{sep}\n")

    stream_proc = start_stream(stream_name, camera_id, profile, region)
    print(f"[stream] PID {stream_proc.pid} — waiting 15s for KVS warm-up...")
    for _ in range(15):
        time.sleep(1)
        _drain_stream_output(stream_proc)

    latencies: list[float] = []
    round_num = 0

    try:
        while rounds == 0 or round_num < rounds:
            round_num += 1
            suffix = f"/{rounds}" if rounds else ""
            ts = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
            print(f"\n{'─'*62}")
            print(f"  [Round {round_num}{suffix}]  {ts}")

            # ── publish ──────────────────────────────────────────────
            payload, t_publish = publish_event(iot, event_type, camera_id, stream_name)
            publish_iso = datetime.fromtimestamp(t_publish, tz=timezone.utc).isoformat()
            print(f"  → IoT published  detected_at={payload['detected_at']}")
            print(f"  ⏳ Polling DynamoDB (timeout {poll_timeout}s, every 3s)...")

            # ── poll ─────────────────────────────────────────────────
            result = poll_result(dynamodb, camera_id, publish_iso,
                                 poll_timeout, DEFAULT_POLL_INTERVAL)
            t_result = time.time()

            # drain any stream output that accumulated
            _drain_stream_output(stream_proc)

            # ── report ───────────────────────────────────────────────
            if result:
                latency = t_result - t_publish
                latencies.append(latency)
                analysis = str(result.get("analysis_result", ""))
                print(f"  ✓ Result  latency={latency:.1f}s")
                print(f"    timestamp : {result.get('timestamp', '')}")
                print(f"    analysis  : {analysis[:160]}")
            else:
                print(f"  ✗ Timeout after {poll_timeout}s — no result in DynamoDB")

            # ── wait for next interval ────────────────────────────────
            if rounds == 0 or round_num < rounds:
                elapsed = time.time() - t_publish
                wait = max(0.0, interval - elapsed)
                if wait > 0:
                    print(f"  ↻ Next round in {wait:.0f}s")
                    deadline = time.time() + wait
                    while time.time() < deadline:
                        time.sleep(min(1.0, deadline - time.time()))
                        _drain_stream_output(stream_proc)

    except KeyboardInterrupt:
        print("\n\nStopped by user.")

    finally:
        print(f"\n[stream] Terminating PID {stream_proc.pid}...")
        stream_proc.terminate()
        try:
            stream_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            stream_proc.kill()

    # ── latency summary ───────────────────────────────────────────────
    print(f"\n{sep}")
    print(f"  Latency Summary  ({len(latencies)}/{round_num} rounds succeeded)")
    if latencies:
        print(f"  avg : {statistics.mean(latencies):.1f}s")
        print(f"  min : {min(latencies):.1f}s")
        print(f"  max : {max(latencies):.1f}s")
        if len(latencies) > 1:
            print(f"  σ   : {statistics.stdev(latencies):.1f}s")
        print("\n  Per-round breakdown:")
        for i, lat in enumerate(latencies, 1):
            print(f"    Round {i:2d}: {lat:.1f}s")
    else:
        print("  No results received.")
    print(f"{sep}\n")


# ─────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Stream video + periodic IoT events + latency measurement"
    )
    parser.add_argument("--stream",      default=DEFAULT_STREAM)
    parser.add_argument("--camera",      default=DEFAULT_CAMERA)
    parser.add_argument("--event-type",  default=DEFAULT_EVENT_TYPE,
                        choices=["zone_dwell", "night_intrusion"])
    parser.add_argument("--interval",    type=int, default=DEFAULT_INTERVAL,
                        help="Seconds between IoT events (default: 30)")
    parser.add_argument("--rounds",      type=int, default=DEFAULT_ROUNDS,
                        help="Number of inference rounds, 0=infinite (default: 0)")
    parser.add_argument("--poll-timeout", type=int, default=DEFAULT_POLL_TIMEOUT,
                        help="Max seconds to wait for DynamoDB result (default: 120)")
    parser.add_argument("--profile",     default=DEFAULT_PROFILE)
    parser.add_argument("--region",      default=DEFAULT_REGION)
    args = parser.parse_args()

    run(
        stream_name=args.stream,
        camera_id=args.camera,
        event_type=args.event_type,
        interval=args.interval,
        rounds=args.rounds,
        poll_timeout=args.poll_timeout,
        profile=args.profile,
        region=args.region,
    )


if __name__ == "__main__":
    main()
