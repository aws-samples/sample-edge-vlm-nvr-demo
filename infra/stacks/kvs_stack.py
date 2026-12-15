from aws_cdk import CfnOutput, Stack
from aws_cdk import aws_kinesisvideo as kinesisvideo
from constructs import Construct

# Phase B: Live/Recorded 분리 스트림 (4 개)
PHASE_B_STREAMS = [
    "demo-street-live",
    "demo-street-recorded",
    "demo-booth-bar-live",
    "demo-booth-bar-recorded",
]

# edge-pivot §3.1: Street moves from KVS Video Stream to KVS WebRTC.
# The video stream for demo-street-recorded stays alive during this phase
# (kvssink path is retired in Phase 2-a); the channel below carries the
# new WebRTC session.
STREET_SIGNALING_CHANNEL_NAME = "demo-street-signaling"


class KvsStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.streams: dict[str, kinesisvideo.CfnStream] = {}
        for name in PHASE_B_STREAMS:
            stream = kinesisvideo.CfnStream(
                self,
                f"Stream-{name}",
                name=name,
                data_retention_in_hours=1,  # C-01: Zero Persistence
            )
            self.streams[name] = stream

        self.street_signaling = kinesisvideo.CfnSignalingChannel(
            self,
            "StreetSignalingChannel",
            name=STREET_SIGNALING_CHANNEL_NAME,
            type="SINGLE_MASTER",
            message_ttl_seconds=60,
        )
        CfnOutput(
            self,
            "StreetSignalingChannelArn",
            value=self.street_signaling.attr_arn,
            export_name="StreetSignalingChannelArn",
        )

        # webrtc.producer 1.0.2+ default channel name (NvrLive override via
        # register-nvr.sh deploy merge). Created here so DescribeSignalingChannel
        # resolves on first run.
        self.recorded_signaling = kinesisvideo.CfnSignalingChannel(
            self,
            "RecordedSignalingChannel",
            name="demo-nvr-recorded-traffic",
            type="SINGLE_MASTER",
            message_ttl_seconds=60,
        )
        self.live_signaling = kinesisvideo.CfnSignalingChannel(
            self,
            "LiveSignalingChannel",
            name="demo-nvr-live-traffic",
            type="SINGLE_MASTER",
            message_ttl_seconds=60,
        )

        # Phase B Task 14: Per-<thing>-{role} signaling channels
        # These replace the shared demo-nvr-{live,recorded}-traffic channels in Phase C.
        NEW_SIGNALING_CHANNELS = [
            "nvr-live-street-signaling",
            "nvr-live-booth-signaling",
            "nvr-recorded-street-signaling",
            "nvr-recorded-booth-signaling",
        ]

        self.new_signaling_channels: dict[str, kinesisvideo.CfnSignalingChannel] = {}
        for ch_name in NEW_SIGNALING_CHANNELS:
            channel = kinesisvideo.CfnSignalingChannel(
                self,
                f"Channel-{ch_name}",
                name=ch_name,
                type="SINGLE_MASTER",
                message_ttl_seconds=60,
            )
            self.new_signaling_channels[ch_name] = channel
