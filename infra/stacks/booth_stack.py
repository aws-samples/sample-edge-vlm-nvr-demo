"""DemoBooth — unified booth_wine_agent Lambda (Phase C).

The Greengrass edge component (com.demo.wine.select) reads its
Thing name from the lifecycle config and invokes this single Lambda
directly via TES creds. Payload carries `thing`/`env` so the Lambda
can route to the right MQTT topic prefix and stamp the right interaction
record in the unified DDB table.
"""
import os

from aws_cdk import CfnOutput, Duration, IgnoreMode, Stack
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from constructs import Construct

_LAMBDAS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "cloud", "lambdas")
_FFMPEG_LAYER_DIR = os.path.join(os.path.dirname(__file__), "..", "layers", "ffmpeg")


class BoothStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        booth_interactions_table: dynamodb.ITable,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Shared ffmpeg Layer (MKV → MP4 remux)
        ffmpeg_layer = lambda_.LayerVersion(
            self,
            "FfmpegLayer",
            layer_version_name="demo-booth-ffmpeg",
            # The /bin/ subtree is gitignored (78 MB static ffmpeg fetched
            # via infra/layers/ffmpeg/Makefile). The default asset bundler
            # honours .gitignore, which strips bin/ — yielding an empty layer
            # and a Lambda runtime FileNotFoundError on /opt/bin/ffmpeg.
            # IgnoreMode.DOCKER_IGNORE skips the .gitignore so the binary is
            # actually shipped.
            code=lambda_.Code.from_asset(
                _FFMPEG_LAYER_DIR,
                ignore_mode=IgnoreMode.DOCKER,
                exclude=["Makefile", ".gitignore"],
            ),
            compatible_runtimes=[lambda_.Runtime.PYTHON_3_12],
            compatible_architectures=[lambda_.Architecture.X86_64],
            description="Static ffmpeg for KVS MKV→MP4 remux (booth_wine_agent)",
        )

        self.wine_agent_unified = self._make_unified_agent(
            booth_interactions_table=booth_interactions_table,
            ffmpeg_layer=ffmpeg_layer,
        )
        # Backward-compat alias (some downstream stacks referenced self.booth_agent)
        self.booth_agent = self.wine_agent_unified

        CfnOutput(
            self,
            "BoothWineAgentArn",
            value=self.wine_agent_unified.function_arn,
            description="ARN for direct invoke from Greengrass wine.select 2.0.0",
        )

    def _make_unified_agent(
        self,
        *,
        booth_interactions_table: dynamodb.ITable,
        ffmpeg_layer: lambda_.LayerVersion,
    ) -> lambda_.Function:
        """Unified agent — reads thing/env from invocation payload."""
        agent = lambda_.Function(
            self,
            "BoothWineAgent",
            function_name="demo-booth-wine-agent",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(_LAMBDAS_DIR, "booth_wine_agent"),
                exclude=["tests", "__pycache__", "*.pyc", "pyproject.toml"],
            ),
            timeout=Duration.minutes(1),
            memory_size=3072,
            layers=[ffmpeg_layer],
            environment={
                "INTERACTIONS_TABLE_NAME": booth_interactions_table.table_name,
            },
        )

        booth_interactions_table.grant_write_data(agent)

        # Scope Bedrock to foundation-model + inference-profile ARNs in
        # this region (exact model IDs vary by region / cross-region inference
        # profile, so we keep a region-scoped wildcard rather than account "*").
        agent.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "bedrock:InvokeModel",
                    "bedrock:InvokeModelWithResponseStream",
                ],
                resources=[
                    f"arn:aws:bedrock:{self.region}::foundation-model/*",
                    f"arn:aws:bedrock:{self.region}:{self.account}:inference-profile/*",
                ],
            )
        )
        # The booth wine agent only reads the booth-bar KVS streams.
        agent.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "kinesisvideo:GetDataEndpoint",
                    "kinesisvideo:GetMedia",
                    "kinesisvideo:GetMediaForFragmentList",
                    "kinesisvideo:ListFragments",
                ],
                resources=[
                    f"arn:aws:kinesisvideo:{self.region}:{self.account}:stream/demo-booth-bar-*",
                ],
            )
        )
        # Publish scoped to the demo/* topic namespace; iot:DescribeEndpoint
        # is a read API with no resource so it stays on "*" in its own statement.
        agent.add_to_role_policy(
            iam.PolicyStatement(
                actions=["iot:Publish"],
                resources=[
                    f"arn:aws:iot:{self.region}:{self.account}:topic/demo/*",
                ],
            )
        )
        agent.add_to_role_policy(
            iam.PolicyStatement(
                actions=["iot:DescribeEndpoint"],
                resources=["*"],  # requires * by API design
            )
        )

        return agent
