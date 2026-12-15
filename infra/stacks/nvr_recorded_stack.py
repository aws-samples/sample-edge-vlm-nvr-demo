"""DemoNvrRecorded — Recorded counterpart to NvrLive.

Provisions 2 CCTV EC2 + 1 NVR EC2, all consuming pre-recorded mp4 assets
from S3 (no live RTSP feeds). The NVR boots with `NVR_ENV=recorded`, which
selects the recorded-stream Greengrass deployment (KVS streams renamed
`*-recorded`, see Phase 3).

  - VPC + cctv_sg + nvr_sg are injected from DemoNetwork (Phase 1).
  - CCTV-street (t3.small) : street.mp4 loop → MediaMTX RTSP /street
  - CCTV-booth  (t3.small) : booth.mov loop   → MediaMTX RTSP /booth
  - NVR  (g4dn.xlarge)     : Greengrass Core consumes both RTSPs via the
                              multi-camera producer + inference components.
"""
import json

from aws_cdk import CfnOutput, Stack
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_iam as iam
from aws_cdk import aws_iot as iot
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_deployment as s3deploy
from constructs import Construct

from .nvr_constants import RECORDED_THING_NAME, TES_ROLE_NAME


# CCTV mp4 sources live under the dashboard bucket
# (s3://demo-dashboard-{account}-{region}/assets/prerecorded/). Uploaded
# out-of-band; see docs/operations.md. Resolved per-account in
# __init__ unless explicit URIs are passed.
_DASHBOARD_ASSETS_KEY_PREFIX = "assets/prerecorded"
_STREET_MP4_FILENAME = "street.mp4"   # 거리 CCTV — 유동 인구 히트맵
_BOOTH_MP4_FILENAME = "booth.mov"     # 부스 BarCam — wine.select 추론


def _cctv_user_data(*, paths: list[dict]) -> ec2.UserData:
    """MediaMTX + ffmpeg loop that republishes one or more mp4s as RTSP.

    paths: list of {"name": <rtsp_path>, "mp4_s3_uri": <s3:// uri>}.
    For each path: (1) S3 download once, (2) systemd rtsp-loop-<name>
    instance, (3) MediaMTX yml `paths:` entry.
    """
    # MediaMTX yml body — one 'publisher' line per path
    paths_yml = "\n".join(
        f"  {p['name']}:\n    source: publisher" for p in paths
    )

    ud = ec2.UserData.for_linux()
    ud.add_commands(
        "set -eux",
        "exec > >(tee /var/log/user-data.log) 2>&1",
        "export DEBIAN_FRONTEND=noninteractive",
        # Wait out cloud-init / unattended-upgrades holding the dpkg lock at
        # first boot — otherwise apt-get fails and `set -e` kills the whole
        # bootstrap (observed: MediaMTX never installed, no RTSP).
        "for i in $(seq 1 60); do fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || break; echo waiting-dpkg-lock; sleep 5; done",
        "apt-get update -qq",
        "apt-get install -y -qq ffmpeg awscli jq curl wget unzip ca-certificates",
        "MMX_VER=1.7.0",
        (
            "cd /opt && wget -q "
            "\"https://github.com/bluenviron/mediamtx/releases/download/"
            "v${MMX_VER}/mediamtx_v${MMX_VER}_linux_amd64.tar.gz\" "
            "&& tar xzf \"mediamtx_v${MMX_VER}_linux_amd64.tar.gz\" "
            "&& mv mediamtx /usr/local/bin/mediamtx "
            "&& chmod +x /usr/local/bin/mediamtx"
        ),
        (
            f"cat > /etc/mediamtx.yml <<'EOF'\n"
            f"rtspAddress: :8554\n"
            f"paths:\n"
            f"{paths_yml}\n"
            f"EOF"
        ),
        (
            "cat > /etc/systemd/system/mediamtx.service <<'EOF'\n"
            "[Unit]\nDescription=MediaMTX RTSP server\nAfter=network.target\n"
            "[Service]\nExecStart=/usr/local/bin/mediamtx /etc/mediamtx.yml\n"
            "Restart=always\nRestartSec=3\n"
            "[Install]\nWantedBy=multi-user.target\n"
            "EOF"
        ),
        "mkdir -p /opt/samples",
    )

    # Per-path mp4 S3 download
    for p in paths:
        ud.add_commands(
            # The mp4 may not be uploaded to S3 yet at first boot; wait for it
            # (up to ~60 min) instead of aborting under `set -e` on a 404.
            f"for i in $(seq 1 120); do "
            f"aws s3 cp '{p['mp4_s3_uri']}' /opt/samples/{p['name']}.mp4 && break || "
            f"{{ echo \"waiting for {p['mp4_s3_uri']} (30s)\"; sleep 30; }}; done",
        )

    # rtsp-loop.sh now takes (path_name, src_mp4) so a single script
    # services all paths via separate systemd units.
    ud.add_commands(
        (
            "cat > /usr/local/bin/rtsp-loop.sh <<'SHELL'\n"
            "#!/bin/bash\n"
            "set -u\n"
            "PATH_NAME=\"$1\"\n"
            "SRC_MP4=\"$2\"\n"
            "while true; do\n"
            "  ffmpeg -hide_banner -loglevel warning -fflags +genpts -re -stream_loop -1 \\\n"
            "    -i \"$SRC_MP4\" \\\n"
            "    -vf 'scale=1280:720,fps=15,setpts=N/(15*TB)' \\\n"
            "    -c:v libx264 -preset veryfast -tune zerolatency \\\n"
            "    -profile:v baseline -pix_fmt yuv420p \\\n"
            "    -g 30 -keyint_min 30 -sc_threshold 0 \\\n"
            "    -b:v 2500k -maxrate 2500k -bufsize 5000k \\\n"
            "    -x264-params repeat-headers=1 \\\n"
            "    -an \\\n"
            "    -avoid_negative_ts make_zero -reset_timestamps 0 \\\n"
            "    -f rtsp -rtsp_transport tcp \\\n"
            "    rtsp://127.0.0.1:8554/${PATH_NAME} || true\n"
            "  echo \"ffmpeg ($PATH_NAME) exited; retry in 5s\" >&2; sleep 5\n"
            "done\n"
            "SHELL"
        ),
        "chmod +x /usr/local/bin/rtsp-loop.sh",
    )

    # Per-path systemd rtsp-loop-<name>.service unit
    for p in paths:
        ud.add_commands(
            (
                f"cat > /etc/systemd/system/rtsp-loop-{p['name']}.service <<EOF\n"
                f"[Unit]\nDescription=RTSP loop ({p['name']})\n"
                f"After=mediamtx.service network-online.target\n"
                f"Requires=mediamtx.service\n"
                f"[Service]\n"
                f"ExecStart=/usr/local/bin/rtsp-loop.sh {p['name']} /opt/samples/{p['name']}.mp4\n"
                f"Restart=always\nRestartSec=5\n"
                f"[Install]\nWantedBy=multi-user.target\n"
                f"EOF"
            ),
        )

    enable_units = " ".join(f"rtsp-loop-{p['name']}" for p in paths)
    ud.add_commands(
        "systemctl daemon-reload",
        f"systemctl enable --now mediamtx {enable_units}",
    )
    return ud


def _nvr_user_data(
    *,
    region: str,
    artifacts_bucket: str,
    thing_group: str,
    tes_role_alias: str,
    thing_name: str,
    producer_cameras_json: str,
    inference_cameras_json: str,
    street_rtsp: str,
    booth_rtsp: str,
) -> ec2.UserData:
    ud = ec2.UserData.for_linux()
    # single-quote escape for shell: '\'' pattern
    prod_shell = producer_cameras_json.replace("'", "'\\''")
    inf_shell = inference_cameras_json.replace("'", "'\\''")
    ud.add_commands(
        "set -eux",
        "exec > >(tee /var/log/user-data.log) 2>&1",
        "export DEBIAN_FRONTEND=noninteractive",
        # Wait out cloud-init / unattended-upgrades / NVIDIA-CUDA apt holding the
        # dpkg lock at first boot — otherwise `apt-get install` fails and `set -e`
        # aborts register-nvr.sh (observed: Greengrass never installed).
        "for i in $(seq 1 60); do fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || break; echo waiting-dpkg-lock; sleep 5; done",
        "apt-get update -qq",
        "apt-get install -y -qq awscli",
        "nvidia-smi | tee /var/log/nvidia-smi-boot.log || echo 'WARN: nvidia-smi missing' | tee /var/log/nvidia-smi-boot.log",
        (
            f"aws s3 cp --region {region} "
            f"s3://{artifacts_bucket}/scripts/register-nvr.sh /tmp/register-nvr.sh"
        ),
        "chmod +x /tmp/register-nvr.sh",
        (
            f"NVR_ENV=recorded "
            f"AWS_REGION={region} "
            f"ARTIFACTS_BUCKET={artifacts_bucket} "
            f"THING_NAME={thing_name} "
            f"THING_GROUP={thing_group} "
            f"TES_ROLE_ALIAS={tes_role_alias} "
            f"STREET_RTSP={street_rtsp} "
            f"BOOTH_RTSP={booth_rtsp} "
            f"PRODUCER_CAMERAS='{prod_shell}' "
            f"INFERENCE_CAMERAS='{inf_shell}' "
            "bash /tmp/register-nvr.sh"
        ),
    )
    return ud


class NvrRecordedStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        vpc: ec2.IVpc,
        cctv_sg: ec2.ISecurityGroup,
        nvr_sg: ec2.ISecurityGroup,
        artifacts_bucket_name: str,
        thing_group_name: str,
        tes_role_alias: str,
        tes_role_arn: str,
        street_mp4_s3_uri: str | None = None,
        booth_mp4_s3_uri: str | None = None,
        ssh_key_name: str | None = None,
        enable_vlm_compare: bool = False,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        assets_prefix = (
            f"s3://demo-dashboard-{self.account}-{self.region}/"
            f"{_DASHBOARD_ASSETS_KEY_PREFIX}"
        )
        street_mp4_s3_uri = (
            street_mp4_s3_uri or f"{assets_prefix}/{_STREET_MP4_FILENAME}"
        )
        booth_mp4_s3_uri = (
            booth_mp4_s3_uri or f"{assets_prefix}/{_BOOTH_MP4_FILENAME}"
        )

        ubuntu_ami = ec2.MachineImage.from_ssm_parameter(
            parameter_name=(
                "/aws/service/canonical/ubuntu/server/22.04/stable/current/"
                "amd64/hvm/ebs-gp2/ami-id"
            ),
            os=ec2.OperatingSystemType.LINUX,
        )

        # NVR 전용: AWS Deep Learning Base OSS Nvidia Driver GPU AMI (Ubuntu 22.04).
        # NVIDIA 드라이버 + CUDA 사전 설치. CCTV 인스턴스는 기존 ubuntu_ami 그대로
        # 사용 (CPU 인코딩이면 충분).
        #
        # Note: AWS 가 공식 SSM public 파라미터(`/aws/service/deeplearning/...`)를
        # 이 account 의 ap-northeast-2 에서 노출하지 않아 (ValidationError:
        # ParameterNotFound) 동일 AMI 를 region-pinned generic_linux 로 직접
        # 참조한다. 2026-05-02 기준 latest. 새 버전으로 갱신하려면
        #   aws ec2 describe-images --owners amazon \
        #     --filters 'Name=name,Values=Deep Learning Base OSS Nvidia Driver GPU AMI*Ubuntu 22.04*' \
        #     --query 'Images | sort_by(@,&CreationDate)[-1].ImageId'
        # 로 확인 후 아래 매핑 교체.
        nvr_ami = ec2.MachineImage.generic_linux({
            "ap-northeast-2": "ami-0832544737cc660f1",
        })

        # Shared CCTV IAM (needs S3 read for source mp4)
        cctv_role = iam.Role(
            self, "CctvRole",
            assumed_by=iam.ServicePrincipal("ec2.amazonaws.com"),
        )
        cctv_role.add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name("AmazonSSMManagedInstanceCore")
        )
        cctv_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:GetObject", "s3:ListBucket"],
                resources=[
                    "arn:aws:s3:::demo-dashboard-*",
                    "arn:aws:s3:::demo-dashboard-*/*",
                    f"arn:aws:s3:::{artifacts_bucket_name}",
                    f"arn:aws:s3:::{artifacts_bucket_name}/*",
                ],
            )
        )

        # ── CCTV instances ───────────────────────────────────────────────────
        self.cctv_street = ec2.Instance(
            self, "CctvStreet",
            vpc=vpc,
            instance_type=ec2.InstanceType("t3.small"),
            machine_image=ubuntu_ami,
            user_data=_cctv_user_data(
                paths=[
                    {"name": "street", "mp4_s3_uri": street_mp4_s3_uri},
                ],
            ),
            security_group=cctv_sg,
            role=cctv_role,
            associate_public_ip_address=True,
            key_name=ssh_key_name,
            block_devices=[
                ec2.BlockDevice(
                    device_name="/dev/sda1",
                    volume=ec2.BlockDeviceVolume.ebs(
                        20, volume_type=ec2.EbsDeviceVolumeType.GP3,
                        encrypted=True,  # at-rest encryption
                    ),
                ),
            ],
        )
        self.cctv_booth = ec2.Instance(
            self, "CctvBooth",
            vpc=vpc,
            instance_type=ec2.InstanceType("t3.small"),
            machine_image=ubuntu_ami,
            user_data=_cctv_user_data(
                paths=[
                    {"name": "booth", "mp4_s3_uri": booth_mp4_s3_uri},
                ],
            ),
            security_group=cctv_sg,
            role=cctv_role,
            associate_public_ip_address=True,
            key_name=ssh_key_name,
            block_devices=[
                ec2.BlockDevice(
                    device_name="/dev/sda1",
                    volume=ec2.BlockDeviceVolume.ebs(
                        20, volume_type=ec2.EbsDeviceVolumeType.GP3,
                        encrypted=True,  # at-rest encryption
                    ),
                ),
            ],
        )

        # ── NVR ──────────────────────────────────────────────────────────────
        nvr_role = iam.Role(
            self, "NvrRole",
            assumed_by=iam.ServicePrincipal("ec2.amazonaws.com"),
        )
        nvr_role.add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name("AmazonSSMManagedInstanceCore")
        )
        # Greengrass/IoT device provisioning (`--provision true`).
        # The IAM *mutation* actions are excluded — the TES role and role alias
        # are pre-created by NvrStack, so provisioning reuses them. The
        # provisioning actions are split by whether they support
        # resource-level scoping.
        #
        # (a) Actions that DO support ARN scoping → bound to the demo thing /
        #     thing-group / shadow / Greengrass-component namespaces this
        #     workload owns (thing names nvr-*, group demo-nvr-group,
        #     components com.demo.*).
        _reg = self.region
        _acc = self.account
        nvr_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "iot:CreateThing", "iot:DescribeThing",
                    "iot:AddThingToThingGroup", "iot:DescribeThingGroup",
                    "iot:CreateThingGroup", "iot:AttachThingPrincipal",
                    "iot:GetThingShadow", "iot:UpdateThingShadow",
                    "iot:DeleteThingShadow",
                ],
                resources=[
                    f"arn:aws:iot:{_reg}:{_acc}:thing/nvr-*",
                    f"arn:aws:iot:{_reg}:{_acc}:thinggroup/demo-nvr-*",
                ],
            )
        )
        nvr_role.add_to_policy(
            iam.PolicyStatement(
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
            )
        )
        # (b) Actions that do NOT support resource-level scoping for this flow:
        #     the cert and IoT policy ARNs are generated by --provision true
        #     (random names, unknown at deploy time), CreateKeysAndCertificate /
        #     DescribeEndpoint / role-alias / STS are account-level, and IoT Jobs
        #     are created against the just-generated thing. These remain on "*".
        nvr_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "iot:CreateKeysAndCertificate", "iot:AttachPolicy",
                    "iot:CreatePolicy", "iot:UpdateCertificate",
                    "iot:GetPolicy", "iot:DescribeRoleAlias",
                    "iot:DescribeEndpoint",
                    # sts:AssumeRole is not granted — provisioning uses
                    # iot:AssumeRoleWithCertificate (role-alias cred provider),
                    # not STS AssumeRole. Only GetCallerIdentity is used.
                    "sts:GetCallerIdentity",
                    "iot:CreateJob", "iot:DescribeJob", "iot:CancelJob",
                    "iot:ListJobs", "iot:GetJobDocument", "iot:UpdateJob",
                    "iot:ListJobExecutionsForJob",
                    "iot:ListJobExecutionsForThing",
                    "iot:DescribeJobExecution",
                ],
                resources=["*"],
            )
        )
        # iam:PassRole scoped to the pre-created TES role only.
        nvr_role.add_to_policy(
            iam.PolicyStatement(
                actions=["iam:PassRole"],
                resources=[
                    f"arn:aws:iam::{self.account}:role/{TES_ROLE_NAME}",
                ],
            )
        )
        # KVS producer (via IMDS) scoped to stream/demo-*. ListStreams is
        # an account-level list API with no resource, so it stays on "*" in its
        # own statement.
        nvr_role.add_to_policy(
            iam.PolicyStatement(
                actions=["kinesisvideo:ListStreams"],
                resources=["*"],  # requires * by API design (list has no resource)
            )
        )
        nvr_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "kinesisvideo:DescribeStream",
                    "kinesisvideo:CreateStream",
                    "kinesisvideo:PutMedia",
                    "kinesisvideo:GetDataEndpoint",
                    "kinesisvideo:TagStream",
                ],
                resources=[
                    f"arn:aws:kinesisvideo:{self.region}:{self.account}:stream/demo-*",
                ],
            )
        )
        # edge-pivot §3.1: Street WebRTC master-side permissions.
        # GetSignalingChannelEndpoint returns the signed WSS URL; ConnectAsMaster
        # opens the session; GetIceServerConfig returns TURN credentials for NAT
        # traversal. Channels are named `nvr-<env>-<role>-signaling` and demo-*
        # (see dashboard/src/env/topology.ts), so bind to any channel in this
        # account/region instead of a global "*".
        nvr_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "kinesisvideo:DescribeSignalingChannel",
                    "kinesisvideo:GetSignalingChannelEndpoint",
                    "kinesisvideo:ConnectAsMaster",
                    "kinesisvideo:GetIceServerConfig",
                ],
                resources=[
                    f"arn:aws:kinesisvideo:{self.region}:{self.account}:channel/*",
                ],
            )
        )
        nvr_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:GetObject", "s3:ListBucket", "s3:PutObject"],
                resources=[
                    f"arn:aws:s3:::{artifacts_bucket_name}",
                    f"arn:aws:s3:::{artifacts_bucket_name}/*",
                ],
            )
        )

        # kvssink IoT role alias — kvssink assumes this role over mTLS so STS temp
        # credentials auto-refresh without process restart.
        kvs_streamer_role = iam.Role(
            self,
            "KvsStreamerRole",
            role_name="demo-nvr-kvs-streamer-role",
            assumed_by=iam.ServicePrincipal("credentials.iot.amazonaws.com"),
        )
        kvs_streamer_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "kinesisvideo:PutMedia",
                    "kinesisvideo:DescribeStream",
                    "kinesisvideo:GetDataEndpoint",
                    "kinesisvideo:TagStream",
                ],
                resources=[
                    f"arn:aws:kinesisvideo:{self.region}:{self.account}:stream/demo-*/*",
                ],
            )
        )
        self.kvs_streamer_role_alias = iot.CfnRoleAlias(
            self,
            "KvsStreamerRoleAlias",
            role_alias="demo-nvr-kvs-streamer-alias",
            role_arn=kvs_streamer_role.role_arn,
            credential_duration_seconds=3600,
        )

        thing_name = RECORDED_THING_NAME

        producer_cameras = [
            {
                "camera_id": "demo-street-recorded",
                "stream_name": "demo-street-recorded",
                "rtsp_url": f"rtsp://{self.cctv_street.instance_private_ip}:8554/street",
            },
            {
                "camera_id": "demo-booth-bar-recorded",
                "stream_name": "demo-booth-bar-recorded",
                "rtsp_url": f"rtsp://{self.cctv_booth.instance_private_ip}:8554/booth",
            },
        ]
        # NOTE: booth-bar wine detection is owned by com.demo.wine.select 2.0.0,
        # not com.demo.nvr.yolo.inference. yolo.inference doesn't recognize the
        # 'wine' mode and would BROKEN if it appeared here.
        inference_cameras = [
            {"camera_id": "demo-street-recorded", "mode": "count"},
        ]

        nvr_user_data = _nvr_user_data(
            region=self.region,
            artifacts_bucket=artifacts_bucket_name,
            thing_group=thing_group_name,
            tes_role_alias=tes_role_alias,
            thing_name=thing_name,
            producer_cameras_json=json.dumps(producer_cameras),
            inference_cameras_json=json.dumps(inference_cameras),
            street_rtsp=f"rtsp://{self.cctv_street.instance_private_ip}:8554/street",
            booth_rtsp=f"rtsp://{self.cctv_booth.instance_private_ip}:8554/booth",
        )

        self.nvr_instance = ec2.Instance(
            self, "NvrInstance",
            vpc=vpc,
            instance_type=ec2.InstanceType("g4dn.xlarge"),
            machine_image=nvr_ami,
            user_data=nvr_user_data,
            security_group=nvr_sg,
            role=nvr_role,
            associate_public_ip_address=True,
            key_name=ssh_key_name,
            block_devices=[
                ec2.BlockDevice(
                    device_name="/dev/sda1",
                    volume=ec2.BlockDeviceVolume.ebs(
                        100, volume_type=ec2.EbsDeviceVolumeType.GP3,
                        encrypted=True,  # at-rest encryption
                    ),
                ),
            ],
        )
        self.nvr_instance.node.add_dependency(self.cctv_street)
        self.nvr_instance.node.add_dependency(self.cctv_booth)

        # ── Outputs ──────────────────────────────────────────────────────────
        CfnOutput(self, "CctvStreetIp", value=self.cctv_street.instance_private_ip)
        CfnOutput(self, "CctvBoothIp", value=self.cctv_booth.instance_private_ip)
        CfnOutput(self, "NvrRecordedInstanceId", value=self.nvr_instance.instance_id)
        CfnOutput(self, "NvrRecordedPublicIp", value=self.nvr_instance.instance_public_ip)
        CfnOutput(
            self, "StreetRtspUrl",
            value=f"rtsp://{self.cctv_street.instance_private_ip}:8554/street",
        )
        CfnOutput(
            self, "BoothRtspUrl",
            value=f"rtsp://{self.cctv_booth.instance_private_ip}:8554/booth",
        )
        CfnOutput(
            self, "NvrBootstrapLog",
            value=(
                f"aws ssm start-session --target {self.nvr_instance.instance_id} "
                "# then tail -f /var/log/user-data.log"
            ),
        )

        # ─────────────────────────────────────────────────────────────────
        # VLM compare (3 EC2: SmolVLM2 256M / 500M / 2.2B)
        # Opt-in via `cdk deploy -c vlm_compare=true`. Disabled by default
        # to avoid $1.1k/month of g4dn.xlarge instances sitting idle.
        # ─────────────────────────────────────────────────────────────────
        if not enable_vlm_compare:
            return

        artifacts_bucket = s3.Bucket.from_bucket_name(
            self, "ArtifactsBucketRef", artifacts_bucket_name,
        )

        vlm_assets = s3deploy.BucketDeployment(
            self, "VlmAssetsDeployment",
            sources=[
                s3deploy.Source.asset("../infra/assets/vlm"),
            ],
            destination_bucket=artifacts_bucket,
            destination_key_prefix="vlm",
            retain_on_delete=False,
            prune=False,  # preserve other objects under /scripts, /components
        )

        vlm_sg = ec2.SecurityGroup(
            self, "VlmSg", vpc=vpc,
            description="SmolVLM2 compare EC2 (outbound-only RTSP to CCTV)",
            allow_all_outbound=True,
        )
        cctv_sg.add_ingress_rule(
            vlm_sg, ec2.Port.tcp(8554), "RTSP TCP from VLM EC2",
        )
        # SSM Session Manager is the default admin path — no inbound
        # SSH is opened. SSH ingress is created ONLY when the operator explicitly
        # passes an admin CIDR: `cdk deploy -c ssh_ingress_cidr=<A.B.C.D/32>`
        # (still gated on ssh_key_name). Without it we skip the rule rather than
        # defaulting to 0.0.0.0/0.
        ssh_cidr = self.node.try_get_context("ssh_ingress_cidr")
        if ssh_key_name and ssh_cidr:
            vlm_sg.add_ingress_rule(
                ec2.Peer.ipv4(ssh_cidr), ec2.Port.tcp(22), "SSH (debug)",
            )

        vlm_role = iam.Role(
            self, "VlmRole",
            assumed_by=iam.ServicePrincipal("ec2.amazonaws.com"),
        )
        vlm_role.add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name(
                "AmazonSSMManagedInstanceCore",
            )
        )
        vlm_role.add_to_policy(
            iam.PolicyStatement(
                actions=["iot:Publish"],
                resources=[
                    # nosemgrep: string-concat-in-list -- intentional single-ARN line wrap (one element)
                    f"arn:aws:iot:{self.region}:{self.account}"
                    ":topic/demo/test/street/vlm/*",
                ],
            )
        )
        vlm_role.add_to_policy(
            iam.PolicyStatement(
                actions=["iot:DescribeEndpoint"],
                resources=["*"],
            )
        )
        vlm_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:GetObject", "s3:ListBucket"],
                resources=[
                    f"arn:aws:s3:::{artifacts_bucket_name}",
                    f"arn:aws:s3:::{artifacts_bucket_name}/*",
                ],
            )
        )

        street_rtsp = f"rtsp://{self.cctv_street.instance_private_ip}:8554/street"

        def _make_vlm(construct_id: str, *, model_id: str, hf_repo: str):
            ud = ec2.UserData.for_linux()
            ud.add_commands(
                "set -eux",
                "exec > >(tee /var/log/user-data.log) 2>&1",
                "export DEBIAN_FRONTEND=noninteractive",
                "apt-get update -qq",
                "apt-get install -y -qq ffmpeg awscli python3-pip jq",
                "nvidia-smi | tee /var/log/nvidia-smi-boot.log "
                "|| echo 'WARN nvidia-smi missing' | tee /var/log/nvidia-smi-boot.log",
                "mkdir -p /opt/vlm /opt/vlm/hfcache",
                # Pull runner + prompt + parser from artifacts bucket
                f"aws s3 cp --region {self.region} "
                f"s3://{artifacts_bucket_name}/vlm/runner.py /opt/vlm/runner.py",
                f"aws s3 cp --region {self.region} "
                f"s3://{artifacts_bucket_name}/vlm/parser.py /opt/vlm/parser.py",
                f"aws s3 cp --region {self.region} "
                f"s3://{artifacts_bucket_name}/vlm/prompt.txt /opt/vlm/prompt.txt",
                # CUDA 12.4 torch wheel first so transformers doesn't pull CPU torch
                "pip3 install --index-url https://download.pytorch.org/whl/cu124 "
                "torch torchvision --quiet",
                "pip3 install 'transformers>=4.45' accelerate pillow num2words boto3 --quiet",
                # Self-check: verify imports + device (non-fatal log)
                "PYTHONPATH=/opt/vlm python3 /opt/vlm/runner.py --self-check "
                "| tee /var/log/vlm-selfcheck.log || true",
                # Pre-download the model snapshot so the service starts fast
                "python3 - <<PYEOF || echo 'WARN: HF prefetch failed; systemd service will retry' | tee -a /var/log/user-data.log\n"
                "import os\n"
                "from transformers import AutoModelForVision2Seq, AutoProcessor\n"
                f"repo = '{hf_repo}'\n"
                "AutoProcessor.from_pretrained(repo, cache_dir='/opt/vlm/hfcache')\n"
                "AutoModelForVision2Seq.from_pretrained(repo, cache_dir='/opt/vlm/hfcache')\n"
                "print('hf prefetch ok', repo)\n"
                "PYEOF",
                # systemd unit
                "cat > /etc/systemd/system/vlm-runner.service <<SVC\n"
                "[Unit]\n"
                f"Description=SmolVLM2 runner ({model_id})\n"
                "After=network-online.target\n"
                "[Service]\n"
                f"Environment=MODEL_ID={model_id}\n"
                f"Environment=HF_REPO={hf_repo}\n"
                f"Environment=RTSP_URL={street_rtsp}\n"
                f"Environment=AWS_REGION={self.region}\n"
                "Environment=PROMPT_PATH=/opt/vlm/prompt.txt\n"
                "Environment=HF_HOME=/opt/vlm/hfcache\n"
                "Environment=PYTHONPATH=/opt/vlm\n"
                "Environment=TARGET_FPS=1.0\n"
                "ExecStart=/usr/bin/python3 /opt/vlm/runner.py\n"
                "Restart=always\n"
                "RestartSec=5\n"
                "[Install]\n"
                "WantedBy=multi-user.target\n"
                "SVC",
                "systemctl daemon-reload",
                "systemctl enable --now vlm-runner",
            )
            inst = ec2.Instance(
                self, construct_id,
                vpc=vpc,
                instance_type=ec2.InstanceType("g4dn.xlarge"),
                machine_image=nvr_ami,
                user_data=ud,
                security_group=vlm_sg,
                role=vlm_role,
                associate_public_ip_address=True,
                key_name=ssh_key_name,
                block_devices=[
                    ec2.BlockDevice(
                        device_name="/dev/sda1",
                        volume=ec2.BlockDeviceVolume.ebs(
                            100, volume_type=ec2.EbsDeviceVolumeType.GP3,
                            encrypted=True,  # at-rest encryption
                        ),
                    ),
                ],
            )
            inst.node.add_dependency(self.cctv_street)
            inst.node.add_dependency(vlm_assets)
            return inst

        self.vlm_256m = _make_vlm(
            "VlmSmol256m",
            model_id="smolvlm2-256m",
            hf_repo="HuggingFaceTB/SmolVLM2-256M-Video-Instruct",
        )
        self.vlm_500m = _make_vlm(
            "VlmSmol500m",
            model_id="smolvlm2-500m",
            hf_repo="HuggingFaceTB/SmolVLM2-500M-Video-Instruct",
        )
        self.vlm_2b = _make_vlm(
            "VlmSmol2b",
            model_id="smolvlm2-2b",
            hf_repo="HuggingFaceTB/SmolVLM2-2.2B-Instruct",
        )

        CfnOutput(self, "Vlm256mPublicIp", value=self.vlm_256m.instance_public_ip)
        CfnOutput(self, "Vlm500mPublicIp", value=self.vlm_500m.instance_public_ip)
        CfnOutput(self, "Vlm2bPublicIp", value=self.vlm_2b.instance_public_ip)
