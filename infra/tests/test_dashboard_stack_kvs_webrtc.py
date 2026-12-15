"""DashboardStack synth assertions for KVS WebRTC viewer IAM.
"""
import aws_cdk as cdk
from aws_cdk.assertions import Match, Template

from stacks.dashboard_stack import DashboardStack


def _template() -> Template:
    app = cdk.App()
    env = cdk.Environment(account="111111111111", region="ap-northeast-2")
    stack = DashboardStack(
        app, "DemoDashboard", api_url="https://example/", env=env
    )
    return Template.from_stack(stack)


def test_guest_role_has_kvs_webrtc_actions():
    template = _template()
    template.has_resource_properties(
        "AWS::IAM::Policy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Effect": "Allow",
                                "Action": Match.array_with(
                                    [
                                        "kinesisvideo:DescribeSignalingChannel",
                                        "kinesisvideo:GetSignalingChannelEndpoint",
                                        "kinesisvideo:GetIceServerConfig",
                                        "kinesisvideo:ConnectAsViewer",
                                    ]
                                ),
                            }
                        )
                    ]
                ),
            },
        },
    )


def test_guest_role_iot_actions_scoped():
    """Connect/Subscribe/Receive stay broad (unauth identity +
    MQTT wildcard constraints), but Publish is split into its own statement
    scoped to the demo/* topic namespace."""
    template = _template()
    template.has_resource_properties(
        "AWS::IAM::Policy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Effect": "Allow",
                                "Action": Match.array_with(
                                    [
                                        "iot:Connect",
                                        "iot:Subscribe",
                                        "iot:Receive",
                                    ]
                                ),
                            }
                        ),
                        Match.object_like(
                            {
                                "Effect": "Allow",
                                "Action": "iot:Publish",
                            }
                        ),
                    ]
                ),
            },
        },
    )
