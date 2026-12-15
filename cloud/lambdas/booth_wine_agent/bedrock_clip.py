"""Bedrock Pegasus call used by booth_wine_agent.

Single Pegasus video pass returns structured JSON about the visitor's
behavior. No Claude follow-up — the Pegasus output IS the analysis result.
Mirrors the pattern in cloud/lambdas/booth_agent/bedrock_clip.py.
"""
from __future__ import annotations

import base64
import json
import logging

import boto3

log = logging.getLogger(__name__)

PEGASUS_MODEL_ID = "twelvelabs.pegasus-1-2-v1:0"

_client = None


def _get_client():
    global _client
    if _client is None:
        _client = boto3.client("bedrock-runtime")
    return _client


def analyze_pegasus(clip_bytes: bytes, prompt: str) -> str:
    """Send MP4 bytes + prompt to Pegasus, return raw text (JSON string)."""
    video_b64 = base64.b64encode(clip_bytes).decode("utf-8")
    resp = _get_client().invoke_model(
        modelId=PEGASUS_MODEL_ID,
        body=json.dumps({
            "inputPrompt": prompt,
            "mediaSource": {"base64String": video_b64},
        }),
        contentType="application/json",
        accept="application/json",
    )
    result = json.loads(resp["body"].read())
    log.info("Pegasus response keys: %s", list(result.keys()))
    return result.get("text", result.get("output", result.get("message", json.dumps(result))))
