#!/usr/bin/env python3
"""E2E test for Phase 1 pipeline.

Usage:
    python e2e_test.py --scenario line_crossing
    python e2e_test.py --scenario zone_dwell --video tmp/test-video.mp4
    python e2e_test.py --scenario all --video tmp/test-video.mp4
"""
import argparse
import os
import json
import sys
import time
from datetime import datetime, timezone

import boto3
import requests

DEFAULT_PROFILE = os.environ.get("AWS_PROFILE", "default")
DEFAULT_REGION = "ap-northeast-2"


def get_api_url(session):
    """Discover API Gateway URL from CloudFormation outputs."""
    cf = session.client("cloudformation")
    resp = cf.describe_stacks(StackName="DemoFunctions")
    for output in resp["Stacks"][0].get("Outputs", []):
        if "DashboardApiEndpoint" in output["OutputKey"]:
            return output["OutputValue"].rstrip("/")
    return None


def get_iot_client(session):
    """Return an iot-data client with the account-specific endpoint resolved."""
    iot = session.client("iot")
    endpoint = iot.describe_endpoint(endpointType="iot:Data-ATS")
    return session.client(
        "iot-data",
        endpoint_url=f"https://{endpoint['endpointAddress']}",
    )


def test_line_crossing(session, api_url):
    """Test FR-02: line_crossing -> DynamoDB -> REST API."""
    print("\n=== Test: line_crossing (FR-02) ===")
    iot = get_iot_client(session)

    count_val = int(time.time()) % 10000

    payload = {
        "event_type": "line_crossing",
        "camera_id": "cam-test",
        "stream_name": "demo-cam-01",
        "detected_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "edge_metadata": {
            "line_id": "e2e-test-line",
            "direction": "in",
            "count_total": count_val,
        },
    }

    print(f"  1. Publishing line_crossing event (count={count_val})...")
    iot.publish(topic="demo/nvr/demo-nvr-01/event", payload=json.dumps(payload).encode())

    print("  2. Waiting 8s for Lambda processing...")
    time.sleep(8)

    print("  3. Checking REST API /counts...")
    resp = requests.get(f"{api_url}/counts", params={"line_id": "e2e-test-line"}, timeout=30)
    items = resp.json()

    found = any(int(item.get("count_total", 0)) == count_val for item in items)
    if found:
        print(f"  PASS — count_total={count_val} found in demo-counts")
    else:
        print(f"  FAIL — count_total={count_val} not found. Got: {items}")
    return found


def test_zone_dwell_with_video(session, api_url, video_path):
    """Test FR-01: upload video -> zone_dwell event -> VLM analysis -> DynamoDB."""
    print("\n=== Test: zone_dwell with KVS video (FR-01) ===")

    if not video_path:
        print("  SKIP — no --video provided")
        return None

    print("  1. Uploading video to KVS demo-cam-01...")
    from upload_video import upload_video
    times = upload_video("demo-cam-01", video_path, DEFAULT_REGION, DEFAULT_PROFILE)

    # Wait for KVS to index fragments before requesting clip
    print("  1b. Waiting 10s for KVS fragment indexing...")
    time.sleep(10)

    print("  2. Publishing zone_dwell event...")
    from publish_event import publish_event
    # detected_at = midpoint of the upload so GetMedia window covers the footage
    detected_at = times["start_time"] + (times["end_time"] - times["start_time"]) / 2
    publish_event(
        event_type="zone_dwell",
        camera_id="cam-e2e",
        stream_name="demo-cam-01",
        detected_at=detected_at,
        profile=DEFAULT_PROFILE,
        region=DEFAULT_REGION,
    )

    print("  3. Waiting 45s for VLM analysis...")
    time.sleep(45)

    print("  4. Checking REST API /events...")
    resp = requests.get(f"{api_url}/events", params={"camera_id": "cam-e2e"}, timeout=30)
    items = resp.json()

    if items:
        print(f"  PASS — {len(items)} event(s) found for cam-e2e")
        for item in items:
            result = item.get("analysis_result", "")
            print(f"     analysis_result={result[:100]}...")
        return True
    else:
        print("  FAIL — no events found for cam-e2e")
        print("     Check CloudWatch /aws/lambda/demo-vlm-analyzer for errors")
        return False


def main():
    parser = argparse.ArgumentParser(description="E2E test for Phase 1 pipeline")
    parser.add_argument("--scenario", required=True,
                        choices=["line_crossing", "zone_dwell", "all"])
    parser.add_argument("--video", default=None, help="Path to test video file")
    parser.add_argument("--profile", default=DEFAULT_PROFILE)
    parser.add_argument("--region", default=DEFAULT_REGION)
    args = parser.parse_args()

    session = boto3.Session(profile_name=args.profile, region_name=args.region)

    print("Discovering API Gateway URL...")
    api_url = get_api_url(session)
    if not api_url:
        print("ERROR: Could not find API Gateway URL", file=sys.stderr)
        sys.exit(1)
    print(f"API URL: {api_url}")

    results = {}

    if args.scenario in ("line_crossing", "all"):
        results["line_crossing"] = test_line_crossing(session, api_url)

    if args.scenario in ("zone_dwell", "all"):
        results["zone_dwell"] = test_zone_dwell_with_video(session, api_url, args.video)

    print("\n=== Summary ===")
    for name, passed in results.items():
        status = "PASS" if passed else ("SKIP" if passed is None else "FAIL")
        print(f"  {name}: {status}")

    if any(v is False for v in results.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
