import logging
from datetime import datetime, timedelta

import boto3

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_CHUNK_SIZE = 64 * 1024  # 64 KB per read


def get_media_bytes(
    stream_name: str,
    start_timestamp: datetime,
    duration_seconds: int = 5,
) -> bytes:
    """Fetch video from KVS using GetMediaForFragmentList (fast, non-streaming).

    ListFragments → GetMediaForFragmentList fetches already-ingested fragments
    without real-time speed constraints, unlike GetMedia which streams at 1x speed.
    Memory-only, C-01 compliant.
    """
    end_timestamp = start_timestamp + timedelta(seconds=duration_seconds)

    kvs = boto3.client("kinesisvideo")

    # Step 1: list fragment numbers in the time window
    archive_endpoint = kvs.get_data_endpoint(
        StreamName=stream_name, APIName="LIST_FRAGMENTS"
    )
    archive = boto3.client(
        "kinesis-video-archived-media",
        endpoint_url=archive_endpoint["DataEndpoint"],
    )

    resp = archive.list_fragments(
        StreamName=stream_name,
        FragmentSelector={
            "FragmentSelectorType": "PRODUCER_TIMESTAMP",
            "TimestampRange": {
                "StartTimestamp": start_timestamp,
                "EndTimestamp": end_timestamp,
            },
        },
    )
    fragments = resp.get("Fragments", [])
    if not fragments:
        raise RuntimeError(
            f"get_media_bytes: no fragments found for stream={stream_name} "
            f"start={start_timestamp.isoformat()} end={end_timestamp.isoformat()}"
        )

    total_ms = sum(f.get("FragmentLengthInMilliseconds", 0) for f in fragments)
    logger.info("ListFragments: %d fragments, total_duration=%.1fs", len(fragments), total_ms / 1000)
    fragment_numbers = [f["FragmentNumber"] for f in fragments]

    # Step 2: fetch all fragments at once (no real-time speed constraint)
    media_endpoint = kvs.get_data_endpoint(
        StreamName=stream_name, APIName="GET_MEDIA_FOR_FRAGMENT_LIST"
    )
    media = boto3.client(
        "kinesis-video-archived-media",
        endpoint_url=media_endpoint["DataEndpoint"],
    )

    response = media.get_media_for_fragment_list(
        StreamName=stream_name,
        Fragments=fragment_numbers,
    )

    chunks = []
    payload = response["Payload"]
    try:
        for chunk in payload.iter_chunks(chunk_size=_CHUNK_SIZE):
            chunks.append(chunk)
    finally:
        payload.close()

    data = b"".join(chunks)
    if not data:
        raise RuntimeError(
            f"get_media_bytes: KVS returned 0 bytes for stream={stream_name}"
        )
    return data
