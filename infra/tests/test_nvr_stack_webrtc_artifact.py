"""Sanity: NvrStack ships every component in _COMPONENT_NAMES.

Edge-redesign Phase C dropped legacy yolo.inference / webrtc.producer /
wine.select.{live,recorded}, leaving only the three unified components.
"""
import aws_cdk as cdk
from aws_cdk.assertions import Template

from stacks.nvr_stack import NvrStack


def _template() -> Template:
    app = cdk.App()
    stack = NvrStack(app, "TestNvr")
    return Template.from_stack(stack)


def _bucket_deployments_by_prefix(template: Template) -> dict[str, dict]:
    """Map DestinationBucketKeyPrefix → resource props for all BucketDeployments."""
    resources = template.find_resources("Custom::CDKBucketDeployment")
    out: dict[str, dict] = {}
    for res in resources.values():
        props = res.get("Properties", {})
        prefix = props.get("DestinationBucketKeyPrefix")
        if prefix is not None:
            out[prefix] = props
    return out


def test_all_nvr_components_have_artifact_and_recipe_deployments():
    deployments = _bucket_deployments_by_prefix(_template())
    components = {
        "com.demo.nvr.kvs.producer": "1.0.0",
        "com.demo.nvr.street.analyze": "1.0.0",
        "com.demo.wine.select": "1.0.0",
    }
    for comp, version in components.items():
        assert f"{comp}/{version}" in deployments, f"missing artifacts for {comp}"
        assert f"recipes/{comp}" in deployments, f"missing recipe for {comp}"
