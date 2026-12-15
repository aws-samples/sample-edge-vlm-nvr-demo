import aws_cdk as cdk
from aws_cdk.assertions import Template

from stacks.network_stack import NetworkStack
from stacks.nvr_recorded_stack import NvrRecordedStack
from stacks.nvr_constants import (
    THING_GROUP_NAME, TES_ROLE_ALIAS,
    artifacts_bucket_name, tes_role_arn,
)

ENV = cdk.Environment(account="111111111111", region="ap-northeast-2")


def _build():
    app = cdk.App()
    net = NetworkStack(app, "DemoNetwork", env=ENV)
    rec = NvrRecordedStack(
        app, "DemoNvrRecorded",
        vpc=net.vpc, cctv_sg=net.cctv_sg, nvr_sg=net.nvr_sg,
        artifacts_bucket_name=artifacts_bucket_name(
            "111111111111", "ap-northeast-2"),
        thing_group_name=THING_GROUP_NAME,
        tes_role_alias=TES_ROLE_ALIAS,
        tes_role_arn=tes_role_arn("111111111111"),
        env=ENV,
    )
    return app, rec


def test_recorded_creates_3_instances():
    _, stack = _build()
    template = Template.from_stack(stack)
    template.resource_count_is("AWS::EC2::Instance", 3)


def test_recorded_userdata_uses_env_recorded():
    _, stack = _build()
    template = Template.from_stack(stack)
    instances = template.find_resources("AWS::EC2::Instance")
    assert any(
        "NVR_ENV=recorded" in str(props.get("Properties", {}).get("UserData", ""))
        for props in instances.values()
    )


def test_recorded_userdata_references_street_and_booth_mp4():
    _, stack = _build()
    rendered = str(Template.from_stack(stack).to_json())
    assert "street.mp4" in rendered
    assert "booth.mov" in rendered
