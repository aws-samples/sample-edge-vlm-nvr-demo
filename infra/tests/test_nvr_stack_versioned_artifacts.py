"""Asserts NvrStack prefixes each artifact BucketDeployment with the
ComponentVersion declared in the corresponding recipe YAML, and that the
version reader correctly extracts three-segment SemVer from a recipe.
"""
from pathlib import Path

import pytest

import aws_cdk as cdk
from aws_cdk.assertions import Template

from stacks.nvr_stack import NvrStack, _read_component_version


_REPO_ROOT = Path(__file__).resolve().parents[2]
_COMPONENTS_DIR = _REPO_ROOT / "greengrass" / "components"


def _recipe(comp: str, filename: str) -> str:
    return str(_COMPONENTS_DIR / comp / "recipes" / filename)


def test_read_component_version_kvs_producer():
    assert _read_component_version(
        _recipe("com.demo.nvr.kvs.producer", "1.0.0.yaml")
    ) == "1.0.0"


def test_read_component_version_street_analyze():
    assert _read_component_version(
        _recipe("com.demo.nvr.street.analyze", "1.0.0.yaml")
    ) == "1.0.0"


def test_read_component_version_wine_select():
    assert _read_component_version(
        _recipe("com.demo.wine.select", "1.0.0.yaml")
    ) == "1.0.0"


def test_read_component_version_raises_on_missing_field(tmp_path: Path):
    bad = tmp_path / "no-version.yaml"
    bad.write_text(
        "RecipeFormatVersion: '2020-01-25'\n"
        "ComponentName: demo.thing\n"
        "Manifests: []\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="ComponentVersion"):
        _read_component_version(str(bad))


def test_read_component_version_raises_on_malformed_version(tmp_path: Path):
    bad = tmp_path / "bad-version.yaml"
    bad.write_text(
        "ComponentVersion: latest\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="ComponentVersion"):
        _read_component_version(str(bad))


def test_read_component_version_accepts_unquoted(tmp_path: Path):
    unquoted = tmp_path / "unquoted.yaml"
    unquoted.write_text(
        "ComponentVersion: 2.3.4\n",
        encoding="utf-8",
    )
    assert _read_component_version(str(unquoted)) == "2.3.4"


def _template() -> Template:
    app = cdk.App()
    stack = NvrStack(app, "TestNvr")
    return Template.from_stack(stack)


def _bucket_deployments_by_prefix(template: Template) -> dict[str, dict]:
    """Map DestinationBucketKeyPrefix → resource props for every deployment."""
    resources = template.find_resources("Custom::CDKBucketDeployment")
    out: dict[str, dict] = {}
    for res in resources.values():
        props = res.get("Properties", {})
        prefix = props.get("DestinationBucketKeyPrefix")
        if prefix is not None:
            out[prefix] = props
    return out


@pytest.mark.parametrize(
    "comp,expected_version",
    [
        ("com.demo.nvr.kvs.producer", "1.0.0"),
        ("com.demo.nvr.street.analyze", "1.0.0"),
        ("com.demo.wine.select", "1.0.0"),
    ],
)
def test_artifact_prefix_matches_recipe_version(comp: str, expected_version: str):
    deployments = _bucket_deployments_by_prefix(_template())
    expected_prefix = f"{comp}/{expected_version}"
    assert expected_prefix in deployments, (
        f"no BucketDeployment targets prefix {expected_prefix!r}; "
        f"saw prefixes: {sorted(deployments.keys())}"
    )
    props = deployments[expected_prefix]
    assert props.get("SourceObjectKeys"), (
        f"BucketDeployment for {expected_prefix} has no source object keys"
    )


def test_recipes_prefix_is_version_agnostic():
    """Recipe bucket deployment stays at recipes/<comp>/ (no version)."""
    deployments = _bucket_deployments_by_prefix(_template())
    for comp in (
        "com.demo.nvr.kvs.producer",
        "com.demo.nvr.street.analyze",
        "com.demo.wine.select",
    ):
        prefix = f"recipes/{comp}"
        assert prefix in deployments, (
            f"missing version-agnostic recipe deployment for {comp}"
        )
