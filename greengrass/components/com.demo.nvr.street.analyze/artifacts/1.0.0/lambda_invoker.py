"""boto3 Lambda Invoke wrapper with payload-size guard.

Synchronous (`RequestResponse`) invocation: request payload limit is 6 MB.
We use sync rather than `Event` because Event caps at 256 KB and our base64
clips routinely exceed that. The caller discards the response — the dashboard
gets the analysis via MQTT publish from the Lambda.
"""
from __future__ import annotations
import json, logging
from typing import Any

import boto3
from botocore.config import Config

log = logging.getLogger(__name__)

PAYLOAD_LIMIT_BYTES = 5_500_000


class LambdaInvoker:
    def __init__(self, function_name: str, client: Any | None = None,
                 region: str = "ap-northeast-2") -> None:
        self.function_name = function_name
        if client is None:
            cfg = Config(region_name=region, read_timeout=60, connect_timeout=5,
                         retries={"max_attempts": 0})
            client = boto3.client("lambda", config=cfg)
        self._client = client

    def invoke(self, payload: dict) -> None:
        body = json.dumps(payload, separators=(",", ":"))
        if len(body) > PAYLOAD_LIMIT_BYTES and payload.get("meta"):
            log.warning("payload %d bytes over limit; dropping meta", len(body))
            payload = {**payload, "meta": {}}
            body = json.dumps(payload, separators=(",", ":"))
        if len(body) > PAYLOAD_LIMIT_BYTES:
            log.error("payload %d bytes still over limit even after meta dropped — skipping invoke", len(body))
            return
        self._client.invoke(
            FunctionName=self.function_name,
            InvocationType="RequestResponse",
            Payload=body.encode("utf-8"),
        )
        log.info("invoked %s payload_bytes=%d trigger=%s thing=%s",
                 self.function_name, len(body), payload.get("trigger"), payload.get("thing"))
