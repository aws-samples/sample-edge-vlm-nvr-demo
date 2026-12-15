# cloud/lambdas/zones_calibrator/greengrass_deploy.py
"""Merge zone configurationUpdate into the existing group deployment and create a new one.
"""
import json
import time

STREET_COMP = "com.demo.nvr.street.analyze"


def serialize_zones_singleline(zones: dict) -> str:
    """Compact single-line JSON to avoid Greengrass YAML pipe-block issues."""
    return json.dumps({
        zid: {"polygon": [[round(float(x), 4), round(float(y), 4)] for x, y in z["polygon"]]}
        for zid, z in zones.items()
    }, separators=(",", ":"))


def merge_components_with_zones(components: dict, zones: dict, line_pass: dict) -> dict:
    """Return a fresh components map with street.analyze configurationUpdate merged."""
    out = {k: dict(v) for k, v in components.items()}
    street = out.setdefault(STREET_COMP, {})
    cu = dict(street.get("configurationUpdate") or {})
    merge = json.loads(cu.get("merge") or "{}")
    merge["Zones"] = serialize_zones_singleline(zones)
    merge["LinePass"] = json.dumps(line_pass, separators=(",", ":"))
    cu["merge"] = json.dumps(merge, separators=(",", ":"))
    street["configurationUpdate"] = cu
    out[STREET_COMP] = street
    return out


def apply_zones(*, client, target_arn: str, zones: dict, line_pass: dict) -> dict:
    """Read latest deployment for target_arn, merge zones, create new deployment."""
    page = client.list_deployments(targetArn=target_arn, historyFilter="LATEST_ONLY")
    deployments = page.get("deployments") or []
    if not deployments:
        raise RuntimeError(f"no deployment exists for target {target_arn}")
    cur_id = deployments[0]["deploymentId"]
    cur = client.get_deployment(deploymentId=cur_id)
    components = merge_components_with_zones(cur.get("components") or {}, zones, line_pass)
    payload = {
        "targetArn": target_arn,
        "deploymentName": f"zones-recalibrate-{int(time.time())}",
        "components": components,
    }
    if "iotJobConfiguration" in cur:
        payload["iotJobConfiguration"] = cur["iotJobConfiguration"]
    if "deploymentPolicies" in cur:
        payload["deploymentPolicies"] = cur["deploymentPolicies"]
    return client.create_deployment(**payload)
