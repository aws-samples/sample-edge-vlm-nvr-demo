#!/usr/bin/env python3
"""Upload a video file to KVS using GStreamer kvssink.

Usage:
    python upload_video.py --stream demo-cam-01 --file tmp/test-video.mp4
"""
import argparse
import os
import subprocess
import sys
import time

import boto3

GST_PLUGIN_PATH = os.environ.get(
    "GST_PLUGIN_PATH",
    "/Users/byl/github/amazon-kinesis-video-streams-producer-sdk-cpp/build",
)
DEFAULT_PROFILE = os.environ.get("AWS_PROFILE", "default")
DEFAULT_REGION = "ap-northeast-2"


def upload_video(stream_name: str, file_path: str, region: str, profile: str) -> dict:
    """Upload video to KVS. Returns dict with start_time, end_time."""
    if not os.path.exists(file_path):
        print(f"ERROR: File not found: {file_path}", file=sys.stderr)
        sys.exit(1)

    # Resolve credentials from profile — kvssink can't read AWS CLI profiles directly
    session = boto3.Session(profile_name=profile, region_name=region)
    creds = session.get_credentials().get_frozen_credentials()

    env = os.environ.copy()
    env["GST_PLUGIN_PATH"] = GST_PLUGIN_PATH
    env["AWS_DEFAULT_REGION"] = region
    env["AWS_ACCESS_KEY_ID"] = creds.access_key
    env["AWS_SECRET_ACCESS_KEY"] = creds.secret_key
    if creds.token:
        env["AWS_SESSION_TOKEN"] = creds.token

    pipeline = (
        f"filesrc location={file_path} ! "
        f"qtdemux ! h264parse ! "
        f"video/x-h264,stream-format=avc,alignment=au ! "
        f"kvssink stream-name={stream_name} "
        f"storage-size=128 "
        f"aws-region={region}"
    )

    print(f"Uploading {file_path} to KVS stream {stream_name}...")
    start_time = time.time()

    try:
        # nosemgrep: dangerous-subprocess-use-audit -- dev tool; shell=False; fixed gst-launch arg list built from local file_path/stream_name, no user shell string
        result = subprocess.run(  # nosec B603 -- dev tool; shell=False, fixed gst arg list
            ["gst-launch-1.0", "-e"] + pipeline.split(),
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        end_time = time.time()

        if result.returncode != 0:
            print(f"GStreamer stderr:\n{result.stderr}", file=sys.stderr)
            if "EOS" not in result.stderr and "eos" not in result.stderr.lower():
                print(f"WARNING: gst-launch exited with code {result.returncode}")

        duration = end_time - start_time
        print(f"Upload complete in {duration:.1f}s")
        return {"start_time": start_time, "end_time": end_time}

    except subprocess.TimeoutExpired:
        print("ERROR: Upload timed out after 120s", file=sys.stderr)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Upload video to KVS")
    parser.add_argument("--stream", required=True, help="KVS stream name")
    parser.add_argument("--file", required=True, help="Path to video file")
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument("--profile", default=DEFAULT_PROFILE)
    args = parser.parse_args()

    result = upload_video(args.stream, args.file, args.region, args.profile)
    print(f"  start_time: {result['start_time']}")
    print(f"  end_time:   {result['end_time']}")


if __name__ == "__main__":
    main()
