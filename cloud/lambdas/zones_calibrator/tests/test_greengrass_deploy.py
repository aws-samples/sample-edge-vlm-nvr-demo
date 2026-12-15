# tests/test_greengrass_deploy.py
import json
from unittest.mock import MagicMock
from greengrass_deploy import (
    serialize_zones_singleline,
    merge_components_with_zones,
    apply_zones,
)


def test_serialize_zones_singleline_no_newlines():
    zones = {
        "zone_aware":    {"polygon": [[0.05,0.55],[0.95,0.55],[1.0,1.0],[0.0,1.0]]},
        "zone_approach": {"polygon": [[0.2,0.3],[0.8,0.3],[0.9,0.55],[0.1,0.55]]},
        "zone_engage":   {"polygon": [[0.3,0.1],[0.7,0.1],[0.78,0.3],[0.22,0.3]]},
    }
    s = serialize_zones_singleline(zones)
    assert "\n" not in s
    parsed = json.loads(s)
    assert parsed["zone_aware"]["polygon"][0] == [0.05, 0.55]


def test_merge_preserves_other_components():
    cur = {
        "components": {
            "com.demo.nvr.kvs.producer": {"componentVersion": "1.1.0"},
            "com.demo.nvr.street.analyze": {"componentVersion": "1.1.2"},
            "com.demo.wine.select": {"componentVersion": "2.0.8"},
        }
    }
    zones = {"zone_aware": {"polygon": [[0,0],[1,0],[1,1],[0,1]]},
             "zone_approach": {"polygon": [[0,0],[1,0],[1,1],[0,1]]},
             "zone_engage":   {"polygon": [[0,0],[1,0],[1,1],[0,1]]}}
    line_pass = {"y": 0.55, "direction": "horizontal"}
    out = merge_components_with_zones(cur["components"], zones, line_pass)
    assert out["com.demo.nvr.kvs.producer"]["componentVersion"] == "1.1.0"
    assert out["com.demo.wine.select"]["componentVersion"] == "2.0.8"
    cu = out["com.demo.nvr.street.analyze"]["configurationUpdate"]
    merged = json.loads(cu["merge"])
    assert "zone_aware" in json.loads(merged["Zones"])
    assert merged["LinePass"] == json.dumps(line_pass, separators=(",", ":"))


def test_apply_zones_calls_create_deployment(monkeypatch):
    fake = MagicMock()
    fake.list_deployments.return_value = {"deployments": [{"deploymentId": "d1"}]}
    fake.get_deployment.return_value = {
        "components": {"com.demo.nvr.street.analyze": {"componentVersion": "1.1.2"}}
    }
    fake.create_deployment.return_value = {"deploymentId": "new-id", "iotJobId": "job-id"}
    out = apply_zones(
        client=fake,
        target_arn="arn:aws:iot:ap-northeast-2:1:thinggroup/demo-nvr-group",
        zones={"zone_aware": {"polygon": [[0,0],[1,0],[1,1],[0,1]]},
               "zone_approach": {"polygon": [[0,0],[1,0],[1,1],[0,1]]},
               "zone_engage":   {"polygon": [[0,0],[1,0],[1,1],[0,1]]}},
        line_pass={"y": 0.55, "direction": "horizontal"},
    )
    assert out["deploymentId"] == "new-id"
    fake.create_deployment.assert_called_once()
