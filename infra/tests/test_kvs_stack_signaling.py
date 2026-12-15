"""Assert KvsStack provisions a Street WebRTC SignalingChannel."""
import aws_cdk as cdk
from aws_cdk.assertions import Template

from stacks.kvs_stack import KvsStack


def _template() -> Template:
    app = cdk.App()
    stack = KvsStack(app, "TestKvs")
    return Template.from_stack(stack)


def test_kvs_stack_has_street_signaling_channel():
    template = _template()

    template.has_resource_properties(
        "AWS::KinesisVideo::SignalingChannel",
        {
            "Name": "demo-street-signaling",
            "Type": "SINGLE_MASTER",
            "MessageTtlSeconds": 60,
        },
    )


def test_kvs_stack_exports_signaling_channel_arn():
    template = _template()

    # The edge-redesign cutover added 4 unified channels
    # (nvr-{live,recorded}-{street,booth}-signaling) alongside the legacy
    # demo-street-signaling. Resolve the legacy channel's logical id by name.
    signaling_resources = template.find_resources("AWS::KinesisVideo::SignalingChannel")
    matches = [
        logical_id
        for logical_id, res in signaling_resources.items()
        if res["Properties"]["Name"] == "demo-street-signaling"
    ]
    assert len(matches) == 1, (
        f"expected exactly one demo-street-signaling channel; saw "
        f"{[(lid, signaling_resources[lid]['Properties']['Name']) for lid in signaling_resources]}"
    )
    (signaling_logical_id,) = matches

    outputs = template.find_outputs("StreetSignalingChannelArn")
    assert len(outputs) == 1

    output = outputs["StreetSignalingChannelArn"]
    assert output["Export"]["Name"] == "StreetSignalingChannelArn"
    assert output["Value"] == {"Fn::GetAtt": [signaling_logical_id, "Arn"]}
