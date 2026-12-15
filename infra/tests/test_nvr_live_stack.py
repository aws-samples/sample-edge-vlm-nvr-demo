import aws_cdk as cdk
from aws_cdk.assertions import Template

from stacks.network_stack import NetworkStack
from stacks.nvr_live_stack import NvrLiveStack
from stacks.nvr_constants import (
    THING_GROUP_NAME, TES_ROLE_ALIAS,
    artifacts_bucket_name, tes_role_arn,
)

ENV = cdk.Environment(account="111111111111", region="ap-northeast-2")


def _build_app():
    app = cdk.App()
    network = NetworkStack(app, "DemoNetwork", env=ENV)
    live = NvrLiveStack(
        app, "DemoNvrLive",
        vpc=network.vpc,
        nvr_sg=network.nvr_sg,
        artifacts_bucket_name=artifacts_bucket_name(
            "111111111111", "ap-northeast-2"),
        thing_group_name=THING_GROUP_NAME,
        tes_role_alias=TES_ROLE_ALIAS,
        tes_role_arn=tes_role_arn("111111111111"),
        env=ENV,
    )
    return app, live


def test_nvr_live_stack_creates_one_ec2_instance():
    _, stack = _build_app()
    template = Template.from_stack(stack)
    template.resource_count_is("AWS::EC2::Instance", 1)


def test_nvr_live_userdata_passes_env_live():
    _, stack = _build_app()
    template = Template.from_stack(stack)
    instances = template.find_resources("AWS::EC2::Instance")
    assert any(
        "NVR_ENV=live" in str(props.get("Properties", {}).get("UserData", ""))
        for props in instances.values()
    )
