"""DemoNvrLive — Cloud NVR EC2 that consumes externally-provided RTSP URLs.

Live RTSP URLs are NOT in the GG deployment. Producer reads them from SSM at
boot and reloads on MQTT cmd. See spec section 5.
"""
import json

from aws_cdk import CfnOutput, Stack
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_iam as iam
from constructs import Construct

from .nvr_constants import LIVE_THING_NAME, TES_ROLE_NAME

NVR_INSTANCE_TYPE = ec2.InstanceType.of(
    ec2.InstanceClass.G4DN, ec2.InstanceSize.XLARGE
)


def _nvr_user_data(
    *, region, artifacts_bucket, thing_group, tes_role_alias,
    thing_name, producer_cameras_json, inference_cameras_json,
) -> ec2.UserData:
    ud = ec2.UserData.for_linux()
    prod_shell = producer_cameras_json.replace("'", "'\\''")
    inf_shell = inference_cameras_json.replace("'", "'\\''")
    ud.add_commands(
        "set -eux",
        "exec > >(tee /var/log/user-data.log) 2>&1",
        "export DEBIAN_FRONTEND=noninteractive",
        "apt-get update -qq",
        "apt-get install -y -qq awscli",
        (
            f"aws s3 cp --region {region} "
            f"s3://{artifacts_bucket}/scripts/register-nvr.sh /tmp/register-nvr.sh"
        ),
        "chmod +x /tmp/register-nvr.sh",
        (
            f"NVR_ENV=live "
            f"AWS_REGION={region} "
            f"ARTIFACTS_BUCKET={artifacts_bucket} "
            f"THING_NAME={thing_name} "
            f"THING_GROUP={thing_group} "
            f"TES_ROLE_ALIAS={tes_role_alias} "
            f"PRODUCER_CAMERAS='{prod_shell}' "
            f"INFERENCE_CAMERAS='{inf_shell}' "
            "bash /tmp/register-nvr.sh"
        ),
    )
    return ud


class NvrLiveStack(Stack):
    def __init__(
        self, scope: Construct, construct_id: str, *,
        vpc: ec2.IVpc,
        nvr_sg: ec2.ISecurityGroup,
        artifacts_bucket_name: str,
        thing_group_name: str,
        tes_role_alias: str,
        tes_role_arn: str,
        ssh_key_name: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        thing_name = LIVE_THING_NAME

        # Producer cameras: empty rtsp_url, runtime fill via SSM.
        producer_cameras = [
            {
                "camera_id": "demo-street-live",
                "stream_name": "demo-street-live",
                "rtsp_url": "",
                "rtsp_ssm_param": "/demo/nvr/live/rtsp/demo-street-live",
            },
            {
                "camera_id": "demo-booth-bar-live",
                "stream_name": "demo-booth-bar-live",
                "rtsp_url": "",
                "rtsp_ssm_param": "/demo/nvr/live/rtsp/demo-booth-bar-live",
            },
        ]
        inference_cameras = [
            {"camera_id": "demo-street-live", "mode": "count"},
            {"camera_id": "demo-booth-bar-live", "mode": "wine"},
        ]

        nvr_role = iam.Role(
            self, "NvrLiveRole",
            assumed_by=iam.ServicePrincipal("ec2.amazonaws.com"),
            description="NVR Live EC2 role - pulls GG bootstrap, reads SSM for RTSP",
        )
        nvr_role.add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name(
                "AmazonSSMManagedInstanceCore"
            )
        )
        nvr_role.add_to_policy(iam.PolicyStatement(
            actions=["s3:GetObject", "s3:ListBucket"],
            resources=[
                f"arn:aws:s3:::{artifacts_bucket_name}",
                f"arn:aws:s3:::{artifacts_bucket_name}/*",
            ],
        ))
        # Greengrass/IoT device provisioning (`--provision true`).
        # IAM *mutation* actions are excluded and greengrass:* is narrowed; the
        # TES role/alias are pre-created by NvrStack. Actions are split by
        # whether they support ARN scoping, mirroring nvr_recorded_stack.
        _reg = self.region
        _acc = self.account
        # (a) scopeable: thing / thing-group / shadow + Greengrass component.
        nvr_role.add_to_policy(iam.PolicyStatement(
            actions=[
                "iot:UpdateThingShadow", "iot:GetThingShadow",
                "iot:CreateThing", "iot:DescribeThing",
                "iot:AddThingToThingGroup", "iot:DescribeThingGroup",
                "iot:AttachThingPrincipal",
            ],
            resources=[
                f"arn:aws:iot:{_reg}:{_acc}:thing/nvr-*",
                f"arn:aws:iot:{_reg}:{_acc}:thinggroup/demo-nvr-*",
            ],
        ))
        nvr_role.add_to_policy(iam.PolicyStatement(
            actions=[
                "greengrass:CreateComponentVersion",
                "greengrass:DescribeComponent",
                "greengrass:CreateDeployment",
                "greengrass:ListDeployments",
                "greengrass:GetDeployment",
            ],
            resources=[
                f"arn:aws:greengrass:{_reg}:{_acc}:components:com.demo.*",
                f"arn:aws:greengrass:{_reg}:{_acc}:coreDevices:nvr-*",
                f"arn:aws:greengrass:{_reg}:{_acc}:deployments:*",
            ],
        ))
        # (b) non-scopeable for this flow (generated cert/policy/job ARNs,
        #     connect/endpoint/role-alias/STS are account-level).
        nvr_role.add_to_policy(iam.PolicyStatement(
            actions=[
                "iot:Connect", "iot:Subscribe", "iot:Receive",
                "iot:CreateKeysAndCertificate", "iot:AttachPolicy",
                "iot:CreatePolicy", "iot:UpdateCertificate",
                "iot:GetPolicy", "iot:DescribeRoleAlias",
                "iot:DescribeEndpoint",
                "iot:CreateJob", "iot:DescribeJob", "iot:CancelJob",
                "iot:ListJobs", "iot:GetJobDocument", "iot:UpdateJob",
                "iot:ListJobExecutionsForJob",
                "iot:ListJobExecutionsForThing",
                "iot:DescribeJobExecution",
                # sts:AssumeRole is not granted — provisioning uses
                # iot:AssumeRoleWithCertificate, not STS AssumeRole.
                "sts:GetCallerIdentity",
            ],
            resources=["*"],
        ))
        # iam:PassRole scoped to the pre-created TES role only.
        nvr_role.add_to_policy(iam.PolicyStatement(
            actions=["iam:PassRole"],
            resources=[f"arn:aws:iam::{self.account}:role/{TES_ROLE_NAME}"],
        ))
        # Device MQTT publish scoped to the demo/* topic namespace.
        nvr_role.add_to_policy(iam.PolicyStatement(
            actions=["iot:Publish"],
            resources=[
                f"arn:aws:iot:{self.region}:{self.account}:topic/demo/*",
            ],
        ))
        # Explicit SSM read for RTSP parameters.
        nvr_role.add_to_policy(iam.PolicyStatement(
            actions=["ssm:GetParameter", "ssm:GetParameters"],
            resources=[
                f"arn:aws:ssm:{self.region}:{self.account}:parameter/demo/nvr/live/rtsp/*",
            ],
        ))
        # KVS Producer SDK uses EC2 instance role credentials (via IMDS) to
        # putMedia into demo-booth-bar-live and demo-street-live. Without these
        # actions the wine.select kvssink subprocess gets HTTP 403 on
        # DescribeStream and never streams. (DemoNvrRecorded’s NvrInstance
        # role gets KVS via the bootstrap policy; live needs it explicitly.)
        # KVS stream actions scoped to stream/demo-* (all demo streams use
        # the demo- prefix). GetDataEndpoint is shared by streams and signaling
        # channels, so it lives with the stream statement (stream putMedia path).
        nvr_role.add_to_policy(iam.PolicyStatement(
            actions=[
                "kinesisvideo:DescribeStream",
                "kinesisvideo:CreateStream",
                "kinesisvideo:GetDataEndpoint",
                "kinesisvideo:PutMedia",
                "kinesisvideo:TagStream",
            ],
            resources=[
                f"arn:aws:kinesisvideo:{self.region}:{self.account}:stream/demo-*",
            ],
        ))
        # WebRTC signaling channels are named `nvr-<env>-<role>-signaling`
        # (see dashboard/src/env/topology.ts) as well as demo-*, so a single
        # name-prefix ARN can't cover them; bind to any channel in this
        # account/region instead of a global "*".
        nvr_role.add_to_policy(iam.PolicyStatement(
            actions=[
                "kinesisvideo:GetSignalingChannelEndpoint",
                "kinesisvideo:DescribeSignalingChannel",
                "kinesisvideo:CreateSignalingChannel",
                "kinesisvideo:ConnectAsMaster",
                "kinesisvideo:ConnectAsViewer",
                "kinesisvideo:GetIceServerConfig",
                "kinesisvideo:SendAlexaOfferToMaster",
                "kinesisvideo:UpdateSignalingChannel",
            ],
            resources=[
                f"arn:aws:kinesisvideo:{self.region}:{self.account}:channel/*",
            ],
        ))

        ubuntu_ami = ec2.MachineImage.from_ssm_parameter(
            parameter_name=(
                "/aws/service/canonical/ubuntu/server/22.04/stable/current/"
                "amd64/hvm/ebs-gp2/ami-id"
            ),
            os=ec2.OperatingSystemType.LINUX,
        )

        nvr_instance = ec2.Instance(
            self, "NvrLive",
            vpc=vpc,
            instance_type=NVR_INSTANCE_TYPE,
            machine_image=ubuntu_ami,
            security_group=nvr_sg,
            role=nvr_role,
            block_devices=[
                ec2.BlockDevice(
                    device_name="/dev/sda1",
                    volume=ec2.BlockDeviceVolume.ebs(80, encrypted=True),
                ),
            ],
            user_data=_nvr_user_data(
                region=self.region,
                artifacts_bucket=artifacts_bucket_name,
                thing_group=thing_group_name,
                tes_role_alias=tes_role_alias,
                thing_name=thing_name,
                producer_cameras_json=json.dumps(producer_cameras),
                inference_cameras_json=json.dumps(inference_cameras),
            ),
            key_name=ssh_key_name,
        )
        self.nvr_instance = nvr_instance

        CfnOutput(self, "NvrLiveInstanceId", value=nvr_instance.instance_id)
        CfnOutput(self, "NvrLivePublicIp", value=nvr_instance.instance_public_ip)
