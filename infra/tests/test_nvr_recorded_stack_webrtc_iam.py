"""Assert NvrRecordedStack's NVR role can act as a KVS WebRTC master."""
import aws_cdk as cdk
from aws_cdk.assertions import Template

from stacks.network_stack import NetworkStack
from stacks.nvr_recorded_stack import NvrRecordedStack


MASTER_ACTIONS = {
    "kinesisvideo:DescribeSignalingChannel",
    "kinesisvideo:GetSignalingChannelEndpoint",
    "kinesisvideo:ConnectAsMaster",
    "kinesisvideo:GetIceServerConfig",
}


def _build_nvr_stack():
    app = cdk.App()
    net = NetworkStack(app, "DemoNetwork")
    stack = NvrRecordedStack(
        app,
        "DemoNvrRecorded",
        vpc=net.vpc,
        cctv_sg=net.cctv_sg,
        nvr_sg=net.nvr_sg,
        artifacts_bucket_name="demo-artifacts-test",
        thing_group_name="demo-nvr-group",
        tes_role_alias="demo-nvr-tes-alias",
        tes_role_arn="arn:aws:iam::111111111111:role/demo-nvr-tes-role",
    )
    return stack


def test_nvr_role_has_webrtc_master_actions():
    template = Template.from_stack(_build_nvr_stack())

    # Collect actions ONLY from policies attached to the NvrRole. CDK emits the
    # role with a logical id of the form "NvrRole<hash>", and each managed-inline
    # policy carries a Roles: [{"Ref": "<RoleLogicalId>"}] property pointing at
    # the role it's bound to. Filtering by that Ref prevents the assertion from
    # being satisfied by actions landing on a sibling role (e.g. KvsStreamerRole).
    policies = template.find_resources("AWS::IAM::Policy")
    nvr_policy_actions: set[str] = set()
    for policy in policies.values():
        roles = policy["Properties"].get("Roles", [])
        role_refs = [r.get("Ref") for r in roles if isinstance(r, dict)]
        if not any(ref and ref.startswith("NvrRole") for ref in role_refs):
            continue
        for stmt in policy["Properties"]["PolicyDocument"]["Statement"]:
            actions = stmt.get("Action", [])
            if isinstance(actions, str):
                actions = [actions]
            nvr_policy_actions.update(actions)

    missing = MASTER_ACTIONS - nvr_policy_actions
    assert not missing, f"Missing WebRTC master actions on NVR role: {missing}"
