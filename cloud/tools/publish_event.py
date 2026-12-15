#!/usr/bin/env python3
"""Publish a test event to IoT Core MQTT.

Usage:
    python publish_event.py --type zone_dwell --camera cam-01 --stream demo-cam-01
    python publish_event.py --type line_crossing --camera cam-02 --stream demo-cam-02 --count 42
"""
import argparse
import os
import json
import time
from datetime import datetime, timezone

import boto3

DEFAULT_PROFILE = os.environ.get("AWS_PROFILE", "default")
DEFAULT_REGION = "ap-northeast-2"


def publish_event(
    event_type: str,
    camera_id: str,
    stream_name: str,
    detected_at: float = None,
    count_total: int = 0,
    profile: str = DEFAULT_PROFILE,
    region: str = DEFAULT_REGION,
) -> dict:
    """Publish event to IoT Core MQTT. Returns the event payload."""
    session = boto3.Session(profile_name=profile, region_name=region)
    _iot_ctrl = session.client("iot")
    _iot_ep = _iot_ctrl.describe_endpoint(endpointType="iot:Data-ATS")
    iot = session.client(
        "iot-data",
        endpoint_url=f"https://{_iot_ep['endpointAddress']}",
    )

    detected_epoch = detected_at or time.time()
    detected_iso = datetime.fromtimestamp(detected_epoch, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )

    edge_metadata = {"confidence": 0.85, "zone_id": "zone-A", "track_ids": ["trk-001"]}
    if event_type == "line_crossing":
        edge_metadata = {
            "line_id": f"{camera_id}-line",
            "direction": "in",
            "count_total": count_total,
        }

    payload = {
        "event_type": event_type,
        "camera_id": camera_id,
        "stream_name": stream_name,
        "detected_at": detected_iso,
        "edge_metadata": edge_metadata,
    }

    topic = "demo/nvr/demo-nvr-01/event"
    print(f"Publishing to {topic}:")
    print(json.dumps(payload, indent=2))

    iot.publish(topic=topic, payload=json.dumps(payload).encode())
    print("Published successfully.")
    return payload


def main():
    parser = argparse.ArgumentParser(description="Publish test event to IoT Core")
    parser.add_argument("--type", required=True, dest="event_type",
                        choices=["zone_dwell", "night_intrusion", "line_crossing"])
    parser.add_argument("--camera", required=True, help="Camera ID (e.g., cam-01)")
    parser.add_argument("--stream", required=True, help="KVS stream name")
    parser.add_argument("--detected-at", type=float, default=None,
                        help="Detection epoch timestamp (default: now)")
    parser.add_argument("--count", type=int, default=0, help="Count total (for line_crossing)")
    parser.add_argument("--profile", default=DEFAULT_PROFILE)
    parser.add_argument("--region", default=DEFAULT_REGION)
    args = parser.parse_args()

    publish_event(
        event_type=args.event_type,
        camera_id=args.camera,
        stream_name=args.stream,
        detected_at=args.detected_at,
        count_total=args.count,
        profile=args.profile,
        region=args.region,
    )


if __name__ == "__main__":
    main()
