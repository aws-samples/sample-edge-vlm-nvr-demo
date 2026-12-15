"""boto3 Lambda Invoke wrapper with payload-size guard.

Lambda synchronous invocation request payload limit is 6 MB. We use Event
invocation type (async, no response payload) so the dashboard receives the
result via MQTT publish from the Lambda itself.
"""
from __future__ import annotations
import json, logging
from typing import Any

import boto3

log = logging.getLogger(__name__)

# 6 MB - safety margin for headers/JSON overhead
PAYLOAD_LIMIT_BYTES = 5_500_000


class LambdaInvoker:
    def __init__(self, function_name: str, client: Any | None = None,
                 region: str = "ap-northeast-2") -> None:
        self.function_name = function_name
        self._client = client or boto3.client("lambda", region_name=region)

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
            InvocationType="Event",
            Payload=body.encode("utf-8"),
        )
        log.info("invoked %s payload_bytes=%d trigger=%s thing=%s",
                 self.function_name, len(body), payload.get("trigger"), payload.get("thing"))
