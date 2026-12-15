"""
DemoNvr — Production Greengrass NVR enablement stack.

Creates the AWS-side surface that an NVR host (on-prem or EC2) registers against:
  - S3 artifacts bucket (component payloads, recipes, register-nvr.sh)
  - CodeBuild project that pre-builds the KVS Producer SDK native .so files
    and uploads them to the artifacts bucket (so NVR hosts never have to build)
  - IoT Thing Group (deployment target)
  - TES Role + Role Alias (Greengrass device's IAM identity)
  - IAM policy granting KVS / IoT / CloudWatch to devices

Component *versions* are NOT registered here; register-nvr.sh on the NVR creates
them via `greengrassv2:CreateComponentVersion` after pulling recipes + .so blobs
from S3.
"""
import os
import re

from aws_cdk import CfnOutput, CustomResource, Duration, RemovalPolicy, Stack
from aws_cdk import aws_codebuild as codebuild
from aws_cdk import aws_iam as iam
from aws_cdk import aws_iot as iot
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_deployment as s3deploy
from aws_cdk import custom_resources as cr
from constructs import Construct

from stacks.nvr_constants import (
    THING_GROUP_NAME,
    TES_ROLE_ALIAS,
    TES_ROLE_NAME,
    artifacts_bucket_name,
)

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_COMPONENTS_DIR = os.path.join(_REPO_ROOT, "greengrass", "components")
_SCRIPTS_DIR = os.path.join(_REPO_ROOT, "infra", "scripts")
_CODEBUILD_DIR = os.path.join(_REPO_ROOT, "infra", "codebuild")

_COMPONENT_NAMES = (
    "com.demo.nvr.kvs.producer",
    "com.demo.nvr.street.analyze",
    "com.demo.wine.select",
)
_KVS_BUILD_PROJECT_NAME = "demo-nvr-kvs-sdk-build"

_VERSION_RE = re.compile(
    r'^\s*ComponentVersion:\s*["\']?([0-9]+\.[0-9]+\.[0-9]+)["\']?\s*$',
    re.M,
)


def _read_component_version(recipe_yaml_path: str) -> str:
    """Extract ComponentVersion from a Greengrass recipe YAML.

    Uses regex to avoid adding PyYAML as a synth-time dependency. Enforces
    three-segment SemVer (Greengrass rejects anything else). Raises
    ValueError if the field is missing or malformed so synth aborts before
    a bad stack is deployed.
    """
    with open(recipe_yaml_path, "r", encoding="utf-8") as f:
        text = f.read()
    m = _VERSION_RE.search(text)
    if not m:
        raise ValueError(
            f"ComponentVersion (three-segment SemVer) not found in "
            f"{recipe_yaml_path}"
        )
    return m.group(1)


class NvrStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ── S3 artifacts bucket ──────────────────────────────────────────────
        self.artifacts_bucket = s3.Bucket(
            self,
            "ArtifactsBucket",
            bucket_name=artifacts_bucket_name(self.account, self.region),
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
            versioned=False,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,  # at-rest encryption
        )

        # Python/shell artifacts for each component. Every component ships a
        # single 1.0.0 on-disk version; the recipe's ComponentVersion is still
        # read back (fails loudly if missing) so a future bump only needs the
        # directory + recipe filename to move together.
        for comp in _COMPONENT_NAMES:
            comp_dir = os.path.join(_COMPONENTS_DIR, comp)
            disk_ver = "1.0.0"
            recipe_filename = "1.0.0.yaml"
            artifacts_path = os.path.join(comp_dir, "artifacts", disk_ver)
            recipe_path = os.path.join(comp_dir, "recipes", recipe_filename)
            # Skip components that aren't fully set up on disk — this guard
            # lets a new component land in _COMPONENT_NAMES before its files
            # exist. Missing ComponentVersion *inside* an existing recipe
            # still fails loudly via _read_component_version below.
            if not os.path.isdir(artifacts_path) or not os.path.isfile(recipe_path):
                continue
            version = _read_component_version(recipe_path)

            # Use last two dotted segments for uniqueness — multiple components
            # end with ".producer" (kvs, webrtc), so a single-segment suffix
            # collides in the CFN logical id space.
            suffix_parts = comp.split(".")[-2:]
            suffix = "-".join(part.capitalize() for part in suffix_parts)

            # Artifacts land under <comp>/<ComponentVersion>/ so bumping
            # the recipe's ComponentVersion relocates bytes cleanly and
            # never overwrites objects pinned by an older component
            # version's SHA-256. Legacy <comp>/1.0.0/ objects, if any,
            # remain under prune=False.
            s3deploy.BucketDeployment(
                self,
                f"Artifacts-{suffix}",
                sources=[s3deploy.Source.asset(artifacts_path)],
                destination_bucket=self.artifacts_bucket,
                destination_key_prefix=f"{comp}/{version}",
                retain_on_delete=False,
                prune=False,
                memory_limit=512,
            )
            # Recipe stays at recipes/<comp>/ (version-agnostic): register-
            # nvr.sh reads whatever YAML is there and honours its own
            # ComponentVersion field.
            s3deploy.BucketDeployment(
                self,
                f"Recipe-{suffix}",
                sources=[s3deploy.Source.asset(
                    os.path.join(comp_dir, "recipes")
                )],
                destination_bucket=self.artifacts_bucket,
                destination_key_prefix=f"recipes/{comp}",
                retain_on_delete=False,
                prune=False,
                memory_limit=512,
            )

        # Bootstrap script
        s3deploy.BucketDeployment(
            self,
            "BootstrapScript",
            sources=[s3deploy.Source.asset(_SCRIPTS_DIR)],
            destination_bucket=self.artifacts_bucket,
            destination_key_prefix="scripts",
            retain_on_delete=False,
            prune=False,
            memory_limit=512,
        )

        # ── KVS SDK pre-build (CodeBuild → S3) ───────────────────────────────
        # buildspec.yml (and any future Dockerfile) live in infra/codebuild/.
        # Upload as a prefix so CodeBuild can fetch it as its source bundle.
        s3deploy.BucketDeployment(
            self,
            "CodeBuildSpec",
            sources=[s3deploy.Source.asset(_CODEBUILD_DIR)],
            destination_bucket=self.artifacts_bucket,
            destination_key_prefix="codebuild",
            retain_on_delete=False,
            prune=False,
            memory_limit=512,
        )

        kvs_build_role = iam.Role(
            self,
            "KvsBuildRole",
            assumed_by=iam.ServicePrincipal("codebuild.amazonaws.com"),
            description="Role for CodeBuild project that compiles KVS Producer SDK",
        )
        self.artifacts_bucket.grant_read_write(kvs_build_role)
        # CreateLogGroup has no resource-level support (stays on "*"),
        # but the stream/put actions are scoped to this CodeBuild project's
        # own log group ARN.
        kvs_build_role.add_to_policy(
            iam.PolicyStatement(
                actions=["logs:CreateLogGroup"],
                resources=["*"],
            )
        )
        kvs_build_role.add_to_policy(
            iam.PolicyStatement(
                actions=["logs:CreateLogStream", "logs:PutLogEvents"],
                resources=[
                    f"arn:aws:logs:{self.region}:{self.account}:"
                    f"log-group:/aws/codebuild/{_KVS_BUILD_PROJECT_NAME}:*",
                ],
            )
        )

        self.kvs_build_project = codebuild.CfnProject(
            self,
            "KvsBuildProject",
            name=_KVS_BUILD_PROJECT_NAME,
            service_role=kvs_build_role.role_arn,
            artifacts=codebuild.CfnProject.ArtifactsProperty(type="NO_ARTIFACTS"),
            source=codebuild.CfnProject.SourceProperty(
                type="S3",
                location=f"{self.artifacts_bucket.bucket_name}/codebuild/",
                build_spec="buildspec.yml",
            ),
            environment=codebuild.CfnProject.EnvironmentProperty(
                type="LINUX_CONTAINER",
                compute_type="BUILD_GENERAL1_LARGE",  # 8 vCPU / 15 GB — ~8min build
                image="aws/codebuild/standard:7.0",
                privileged_mode=True,  # Docker-in-Docker: build inside ubuntu:22.04
                environment_variables=[
                    codebuild.CfnProject.EnvironmentVariableProperty(
                        name="ARTIFACTS_BUCKET",
                        value=self.artifacts_bucket.bucket_name,
                    ),
                    codebuild.CfnProject.EnvironmentVariableProperty(
                        name="AWS_REGION",
                        value=self.region,
                    ),
                ],
            ),
            timeout_in_minutes=30,
        )

        # Custom Resource that kicks off the first build on cdk deploy (fire-and-forget).
        # It does NOT wait for completion — so cdk deploy stays fast; the build
        # finishes asynchronously and uploads .so files directly to S3.
        cr_role = iam.Role(
            self,
            "KvsBuildTriggerRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
        )
        cr_role.add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name(
                "service-role/AWSLambdaBasicExecutionRole"
            )
        )
        cr_role.add_to_policy(
            iam.PolicyStatement(
                actions=["codebuild:StartBuild"],
                resources=[self.kvs_build_project.attr_arn],
            )
        )
        start_build_fn = lambda_.Function(
            self,
            "KvsBuildTriggerFn",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="index.handler",
            timeout=Duration.minutes(1),
            role=cr_role,
            log_retention=logs.RetentionDays.ONE_WEEK,
            code=lambda_.Code.from_inline(
                "import json, os, boto3\n"
                "cb = boto3.client('codebuild')\n"
                "def handler(event, _ctx):\n"
                "    if event.get('RequestType') == 'Delete':\n"
                "        # CFN rejects a PhysicalResourceId change on Delete —\n"
                "        # echo the current one back unchanged.\n"
                "        return {'PhysicalResourceId': event['PhysicalResourceId']}\n"
                "    r = cb.start_build(projectName=os.environ['PROJECT'])\n"
                "    return {\n"
                "        'PhysicalResourceId': r['build']['id'],\n"
                "        'Data': {'BuildId': r['build']['id']},\n"
                "    }\n"
            ),
            environment={"PROJECT": _KVS_BUILD_PROJECT_NAME},
        )
        provider = cr.Provider(
            self, "KvsBuildTriggerProvider", on_event_handler=start_build_fn
        )
        self.kvs_build_trigger = CustomResource(
            self,
            "KvsBuildTrigger",
            service_token=provider.service_token,
            properties={
                # Force CR invocation whenever buildspec changes
                "BuildspecVersion": str(
                    os.path.getmtime(os.path.join(_CODEBUILD_DIR, "buildspec.yml"))
                ),
            },
        )
        self.kvs_build_trigger.node.add_dependency(self.kvs_build_project)

        # ── IoT Thing Group (deployment target) ──────────────────────────────
        self.thing_group_name = THING_GROUP_NAME
        self.thing_group = iot.CfnThingGroup(
            self,
            "NvrThingGroup",
            thing_group_name=self.thing_group_name,
        )

        # ── TES Role (Greengrass device IAM) ─────────────────────────────────
        self.tes_role = iam.Role(
            self,
            "GreengrassTesRole",
            role_name=TES_ROLE_NAME,
            assumed_by=iam.ServicePrincipal("credentials.iot.amazonaws.com"),
            description="Token Exchange Service role assumed by NVR Greengrass devices",
        )
        # KVS actions scoped to the demo stream/channel namespaces the
        # device actually produces to (all demo KVS resources use the demo-
        # prefix; signaling channels are created lazily so channel/* is used,
        # matching nvr_recorded/nvr_live/booth).
        self.tes_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "kinesisvideo:DescribeStream",
                    "kinesisvideo:CreateStream",
                    "kinesisvideo:GetDataEndpoint",
                    "kinesisvideo:PutMedia",
                    "kinesisvideo:TagStream",
                ],
                resources=[
                    f"arn:aws:kinesisvideo:{self.region}:{self.account}:stream/demo-*",
                    f"arn:aws:kinesisvideo:{self.region}:{self.account}:stream/demo-*/*",
                ],
            )
        )
        self.tes_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "kinesisvideo:DescribeSignalingChannel",
                    "kinesisvideo:CreateSignalingChannel",
                    "kinesisvideo:GetSignalingChannelEndpoint",
                    "kinesisvideo:GetIceServerConfig",
                    "kinesisvideo:ConnectAsMaster",
                ],
                resources=[
                    f"arn:aws:kinesisvideo:{self.region}:{self.account}:channel/*",
                ],
            )
        )
        # IoT connect/receive/subscribe + Greengrass data-plane self-management.
        # These are read/connect actions or (for GreengrassV2) actions that do
        # not support resource-level scoping, so they stay on "*". iot:Publish
        # is scoped to demo/* separately below.
        self.tes_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "iot:Connect",
                    "iot:Receive",
                    "iot:Subscribe",
                    "iot:DescribeEndpoint",
                    # Greengrass self-management (narrowed from
                    # greengrass:* to the GreengrassV2 data-plane actions a
                    # running core actually calls — component/deployment
                    # resolution + telemetry. Control-plane mutation is done at
                    # provisioning time by the instance role, not the TES role.)
                    "greengrass:ListComponents",
                    "greengrass:DescribeComponent",
                    "greengrass:GetComponent",
                    "greengrass:GetComponentVersionArtifact",
                    "greengrass:ResolveComponentCandidates",
                    "greengrass:ListDeployments",
                    "greengrass:GetDeployment",
                    "greengrass:GetDeploymentConfiguration",
                    "greengrass:ListThingGroupsForCoreDevice",
                    "greengrass:GetConnectivityInfo",
                    "greengrass:UpdateConnectivityInfo",
                    "greengrass:PutCertificateAuthorities",
                    "greengrass:VerifyClientDeviceIdentity",
                    "greengrass:VerifyClientDeviceIoTCertificateAssociation",
                    "greengrass:GetConfiguration",
                    "greengrass:UpdateCoreDeviceHealth",
                ],
                resources=["*"],
            )
        )
        # Artifacts bucket read — scoped to the demo artifacts bucket.
        self.tes_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:GetObject", "s3:GetBucketLocation"],
                resources=[
                    self.artifacts_bucket.bucket_arn,
                    f"{self.artifacts_bucket.bucket_arn}/*",
                ],
            )
        )
        # CloudWatch logs — CreateLogGroup has no resource-level support; the
        # stream/put/describe actions are scoped to the Greengrass log groups.
        self.tes_role.add_to_policy(
            iam.PolicyStatement(
                actions=["logs:CreateLogGroup"],
                resources=["*"],
            )
        )
        self.tes_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "logs:CreateLogStream",
                    "logs:PutLogEvents",
                    "logs:DescribeLogStreams",
                ],
                resources=[
                    f"arn:aws:logs:{self.region}:{self.account}:"
                    f"log-group:/aws/greengrass/*",
                ],
            )
        )
        # Device MQTT publish scoped to the demo/* topic namespace.
        self.tes_role.add_to_policy(
            iam.PolicyStatement(
                actions=["iot:Publish"],
                resources=[
                    f"arn:aws:iot:{self.region}:{self.account}:topic/demo/*",
                ],
            )
        )
        # Edge components (wine.select, street.analyze) invoke
        # the unified Lambdas directly via TES creds. String-templated ARNs
        # avoid a DemoNvr → DemoBooth/DemoFunctions synth
        # dependency; function names are pinned by the respective stacks.
        self.tes_role.add_to_policy(
            iam.PolicyStatement(
                actions=["lambda:InvokeFunction"],
                resources=[
                    f"arn:aws:lambda:{self.region}:{self.account}:function:demo-booth-wine-agent",
                    f"arn:aws:lambda:{self.region}:{self.account}:function:demo-street-narrator",
                ],
            )
        )
        self.artifacts_bucket.grant_read(self.tes_role)
        # Edge writes raw-frame snapshots to snapshots/{thing}/latest.jpg
        # for the admin Zone Recalibrate Claude vision flow (street.analyze
        # 1.1.3+). Scope to the snapshots/ prefix only.
        self.tes_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:PutObject"],
                resources=[f"{self.artifacts_bucket.bucket_arn}/snapshots/*"],
            )
        )

        # Role Alias — Greengrass uses this alias to request temp credentials
        self.role_alias_name = TES_ROLE_ALIAS
        self.role_alias = iot.CfnRoleAlias(
            self,
            "TesRoleAlias",
            role_alias=self.role_alias_name,
            role_arn=self.tes_role.role_arn,
        )

        # ── Outputs ──────────────────────────────────────────────────────────
        CfnOutput(self, "ArtifactsBucketName", value=self.artifacts_bucket.bucket_name)
        CfnOutput(self, "ThingGroupName", value=self.thing_group_name)
        CfnOutput(self, "TesRoleAliasName", value=self.role_alias_name)
        CfnOutput(
            self,
            "KvsSdkBuildProject",
            value=_KVS_BUILD_PROJECT_NAME,
            description="CodeBuild project that compiles libgstkvssink.so. "
            "Re-run with `aws codebuild start-build --project-name <value>`.",
        )
        CfnOutput(
            self,
            "BootstrapCommand",
            value=(
                "sudo AWS_REGION={region} "
                "ARTIFACTS_BUCKET={bucket} "
                "RTSP_URL=rtsp://<camera> "
                "bash register-nvr.sh".format(
                    region=self.region,
                    bucket=self.artifacts_bucket.bucket_name,
                )
            ),
            description="Run on any Linux NVR after fetching scripts/register-nvr.sh from the artifacts bucket",
        )
