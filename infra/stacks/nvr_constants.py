"""Shared identifiers for the NVR Greengrass demo deployment.

Centralised so DemoNvr (creates the bucket / thing group / role) and
DemoNvrTest (consumes them in IAM, S3 cp commands, and Greengrass
bootstrap) refer to the same literals at synth time. This avoids the
cross-stack Fn::ImportValue that would otherwise lock DemoNvr deploys.
"""

THING_GROUP_NAME = "demo-nvr-group"
TES_ROLE_NAME = "demo-nvr-tes-role"
TES_ROLE_ALIAS = "demo-nvr-tes-alias"


def artifacts_bucket_name(account: str, region: str) -> str:
    """Deterministic name for the Greengrass artifacts S3 bucket."""
    return f"demo-nvr-artifacts-{account}-{region}"


def tes_role_arn(account: str) -> str:
    """ARN of the Greengrass TES IAM role created by DemoNvr."""
    return f"arn:aws:iam::{account}:role/{TES_ROLE_NAME}"


LIVE_THING_NAME = "nvr-live"
RECORDED_THING_NAME = "nvr-recorded"
