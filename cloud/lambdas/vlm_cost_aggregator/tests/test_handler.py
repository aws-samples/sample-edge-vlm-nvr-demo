"""vlm_cost_aggregator — example tests (DDB Stream → model_cost publish)."""
from __future__ import annotations

import json

import pytest

import handler as h


@pytest.fixture(autouse=True)
def _stub_iot(monkeypatch):
    published = []

    class _IoT:
        def publish(self, topic, payload, qos):
            published.append({"topic": topic, "payload": json.loads(payload)})

    monkeypatch.setattr(h, "_iot", _IoT())
    h._published = published
    return published


def _insert(thing, model, usd, cascaded=False):
    return {
        "eventName": "INSERT",
        "dynamodb": {"NewImage": {
            "thing": {"S": thing},
            "model": {"S": model},
            "usd": {"N": str(usd)},
            "cascaded": {"BOOL": cascaded},
        }},
    }


def test_single_insert_publishes_model_cost():
    ev = {"Records": [_insert("nvr-live", "twelvelabs.pegasus-1-2-v1:0", 0.000249)]}
    out = h.lambda_handler(ev, None)
    assert out["published"] == 1
    p = h._published[0]
    assert p["topic"] == "demo/nvr-live/street/model_cost"
    assert p["payload"]["delta_calls"] == 1
    assert abs(p["payload"]["delta_usd_estimated"] - 0.000249) < 1e-9


def test_aggregates_by_thing_and_model():
    ev = {"Records": [
        _insert("nvr-live", "twelvelabs.pegasus-1-2-v1:0", 0.0002),
        _insert("nvr-live", "twelvelabs.pegasus-1-2-v1:0", 0.0002),
        _insert("nvr-live", "apac.anthropic.claude-haiku-4-5-20251001-v1:0",
                0.0039, cascaded=True),
    ]}
    h.lambda_handler(ev, None)
    p = h._published[0]["payload"]
    assert p["delta_calls"] == 3
    assert p["delta_cascaded"] == 1
    assert p["by_model"]["twelvelabs.pegasus-1-2-v1:0"]["calls"] == 2
    assert p["by_model"]["apac.anthropic.claude-haiku-4-5-20251001-v1:0"]["calls"] == 1


def test_multiple_things_separate_topics():
    ev = {"Records": [
        _insert("nvr-live", "twelvelabs.pegasus-1-2-v1:0", 0.0002),
        _insert("nvr-recorded", "twelvelabs.pegasus-1-2-v1:0", 0.0002),
    ]}
    out = h.lambda_handler(ev, None)
    assert out["published"] == 2
    topics = {p["topic"] for p in h._published}
    assert topics == {"demo/nvr-live/street/model_cost", "demo/nvr-recorded/street/model_cost"}


def test_ignores_modify_remove():
    ev = {"Records": [
        {"eventName": "MODIFY", "dynamodb": {"NewImage": {"thing": {"S": "x"}}}},
        {"eventName": "REMOVE", "dynamodb": {"OldImage": {"thing": {"S": "x"}}}},
    ]}
    out = h.lambda_handler(ev, None)
    assert out["published"] == 0


def test_handles_missing_usd_gracefully():
    rec = {"eventName": "INSERT", "dynamodb": {"NewImage": {
        "thing": {"S": "nvr-live"}, "model": {"S": "m"}}}}  # no usd
    out = h.lambda_handler({"Records": [rec]}, None)
    assert out["published"] == 1
    assert h._published[0]["payload"]["delta_usd_estimated"] == 0.0
