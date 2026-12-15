"""Asserts NvrStack/NvrRecordedStack synth without cross-stack Fn::ImportValue.
"""
import json

import aws_cdk as cdk
from aws_cdk.assertions import Template

from stacks.network_stack import NetworkStack
from stacks.nvr_recorded_stack import NvrRecordedStack
from stacks.nvr_stack import NvrStack
from stacks.nvr_constants import (
    THING_GROUP_NAME,
    TES_ROLE_ALIAS,
    artifacts_bucket_name,
    tes_role_arn,
)


_ACCOUNT = "111111111111"
_REGION = "ap-northeast-2"


def _two_stacks() -> tuple[Template, Template]:
    app = cdk.App()
    env = cdk.Environment(account=_ACCOUNT, region=_REGION)
    nvr = NvrStack(app, "DemoNvr", env=env)
    net = NetworkStack(app, "DemoNetwork", env=env)
    recorded = NvrRecordedStack(
        app,
        "DemoNvrRecorded",
        vpc=net.vpc,
        cctv_sg=net.cctv_sg,
        nvr_sg=net.nvr_sg,
        artifacts_bucket_name=artifacts_bucket_name(_ACCOUNT, _REGION),
        thing_group_name=THING_GROUP_NAME,
        tes_role_alias=TES_ROLE_ALIAS,
        tes_role_arn=tes_role_arn(_ACCOUNT),
        env=env,
    )
    recorded.add_dependency(nvr)
    return Template.from_stack(nvr), Template.from_stack(recorded)


def test_artifacts_bucket_name_helper():
    assert (
        artifacts_bucket_name("111111111111", "ap-northeast-2")
        == "demo-nvr-artifacts-111111111111-ap-northeast-2"
    )


def test_tes_role_arn_helper():
    assert (
        tes_role_arn("111111111111")
        == "arn:aws:iam::111111111111:role/demo-nvr-tes-role"
    )


def test_no_cross_stack_export_in_nvr_template():
    nvr_template, _ = _two_stacks()
    text = json.dumps(nvr_template.to_json())
    assert "ExportsOutputRefArtifactsBucket" not in text, (
        "DemoNvr still synthesises a cross-stack export for "
        "ArtifactsBucket"
    )


def test_no_fn_import_value_from_nvr_stack_in_recorded_template():
    """Recorded stack must not import ArtifactsBucket / ThingGroup / RoleAlias
    from NvrStack — those are passed as literal kwargs (spec 2026-05-13).
    Imports from NetworkStack (Vpc, SGs) are expected and intentional.
    """
    _, recorded_template = _two_stacks()
    text = json.dumps(recorded_template.to_json())
    # Specifically forbid any export name that came from NvrStack outputs.
    forbidden_substrings = (
        "ExportsOutputRefArtifactsBucket",
        "ExportsOutputRefTesRole",
        "ExportsOutputRefNvrThingGroup",
    )
    for needle in forbidden_substrings:
        assert needle not in text, (
            f"DemoNvrRecorded still imports {needle!r} from DemoNvr"
        )


def test_nvr_stack_bucket_uses_constant_name():
    """Belt-and-suspenders: NvrStack's bucket name matches the helper."""
    nvr_template, _ = _two_stacks()
    nvr_template.has_resource_properties(
        "AWS::S3::Bucket",
        {"BucketName": artifacts_bucket_name(_ACCOUNT, _REGION)},
    )
