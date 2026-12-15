from unittest.mock import MagicMock
import json, base64

from lambda_invoker import LambdaInvoker, PAYLOAD_LIMIT_BYTES


def test_invoke_within_limit_calls_lambda():
    client = MagicMock()
    client.invoke.return_value = {"StatusCode": 200}
    inv = LambdaInvoker(function_name="demo-street-narrator", client=client)
    inv.invoke(payload={
        "thing": "nvr-live", "role": "street", "trigger": "manual",
        "t0": "2026-05-17T01:00:00Z", "t1": "2026-05-17T01:00:10Z",
        "clip_b64": base64.b64encode(b"x" * 1000).decode(),
        "meta": {},
    })
    client.invoke.assert_called_once()
    call_args = client.invoke.call_args[1]
    assert call_args["FunctionName"] == "demo-street-narrator"
    # RequestResponse (not Event): async invokes cap payloads at 256 KB,
    # while base64 clips routinely exceed that. See lambda_invoker docstring.
    assert call_args["InvocationType"] == "RequestResponse"


def test_invoke_drops_meta_when_over_limit():
    client = MagicMock()
    client.invoke.return_value = {"StatusCode": 200}
    inv = LambdaInvoker(function_name="demo-street-narrator", client=client)
    huge_meta = {"tracks": [{"id": i, "x": 1, "y": 1} for i in range(100000)]}
    huge_clip = base64.b64encode(b"y" * (PAYLOAD_LIMIT_BYTES // 2)).decode()
    inv.invoke(payload={
        "thing": "nvr-live", "role": "street", "trigger": "auto",
        "t0": "...", "t1": "...", "clip_b64": huge_clip, "meta": huge_meta,
    })
    body = json.loads(client.invoke.call_args[1]["Payload"])
    assert body["meta"] == {}    # meta dropped to fit


def test_invoke_skips_when_clip_alone_too_big():
    client = MagicMock()
    inv = LambdaInvoker(function_name="demo-street-narrator", client=client)
    huge_clip = base64.b64encode(b"z" * (PAYLOAD_LIMIT_BYTES + 100)).decode()
    inv.invoke(payload={
        "thing": "nvr-live", "role": "street", "trigger": "auto",
        "t0": "...", "t1": "...", "clip_b64": huge_clip, "meta": {},
    })
    client.invoke.assert_not_called()
