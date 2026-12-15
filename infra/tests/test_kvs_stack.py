import aws_cdk as cdk
from aws_cdk.assertions import Template

from stacks.kvs_stack import KvsStack, PHASE_B_STREAMS


def _template() -> Template:
    app = cdk.App()
    stack = KvsStack(app, "TestStack")
    return Template.from_stack(stack)


def test_creates_four_kvs_streams():
    template = _template()
    # Phase B: 2 street + 2 booth-bar = 4
    template.resource_count_is("AWS::KinesisVideo::Stream", 4)


def test_phase_b_stream_names():
    template = _template()
    expected = {
        "demo-street-live",
        "demo-street-recorded",
        "demo-booth-bar-live",
        "demo-booth-bar-recorded",
    }
    assert expected == set(PHASE_B_STREAMS)
    for name in expected:
        template.has_resource_properties("AWS::KinesisVideo::Stream", {
            "Name": name,
        })


def test_all_streams_retention_one_hour():
    template = _template()
    streams = template.find_resources("AWS::KinesisVideo::Stream")
    for logical_id, resource in streams.items():
        assert resource["Properties"]["DataRetentionInHours"] == 1, (
            f"{logical_id} must have DataRetentionInHours=1 (C-01 Zero Persistence)"
        )


def test_creates_new_per_thing_role_signaling_channels():
    """Task 14: Verify 4 new per-<thing>-{role} signaling channels exist."""
    template = _template()
    expected_names = [
        "nvr-live-street-signaling",
        "nvr-live-booth-signaling",
        "nvr-recorded-street-signaling",
        "nvr-recorded-booth-signaling",
    ]
    for name in expected_names:
        template.has_resource_properties(
            "AWS::KinesisVideo::SignalingChannel",
            {"Name": name, "Type": "SINGLE_MASTER"}
        )


def test_signaling_channel_count():
    """Verify total signaling channel count: 3 legacy + 4 new = 7."""
    template = _template()
    # 3 legacy: demo-street-signaling, demo-nvr-recorded-traffic, demo-nvr-live-traffic
    # 4 new: nvr-{live,recorded}-{street,booth}-signaling
    template.resource_count_is("AWS::KinesisVideo::SignalingChannel", 7)
