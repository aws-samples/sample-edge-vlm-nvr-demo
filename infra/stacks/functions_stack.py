import os
from aws_cdk import Duration, Stack
from aws_cdk import aws_apigateway as apigateway
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_lambda_event_sources as event_sources
from aws_cdk import aws_logs as logs
from aws_cdk import aws_sns as sns
from constructs import Construct

from .nvr_constants import artifacts_bucket_name

_LAMBDAS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "cloud", "lambdas")

class FunctionsStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, *,
                 events_table: dynamodb.ITable,
                 counts_table: dynamodb.ITable,
                 alerts_table: dynamodb.ITable,
                 vlm_usage_table: dynamodb.ITable | None = None,
                 staff_topic: sns.ITopic,
                 security_topic: sns.ITopic,
                 safety_topic: sns.ITopic,
                 admin_user_pool: cognito.IUserPool | None = None,
                 thing_group_name: str = "demo-nvr-group",
                 **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # --- alert-handler ---
        self.alert_handler = lambda_.Function(self, "AlertHandler",
            function_name="demo-alert-handler",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(_LAMBDAS_DIR, "alert_handler"),
                exclude=["tests", "__pycache__", "*.pyc", "pyproject.toml"],
            ),
            timeout=Duration.seconds(60),
            environment={
                "STAFF_TOPIC_ARN": staff_topic.topic_arn,
                "SECURITY_TOPIC_ARN": security_topic.topic_arn,
                "SAFETY_TOPIC_ARN": safety_topic.topic_arn,
                "ALERTS_TABLE_NAME": alerts_table.table_name,
            },
        )
        self.alert_handler.add_event_source(
            event_sources.DynamoEventSource(events_table,
                starting_position=lambda_.StartingPosition.LATEST,
                batch_size=5, retry_attempts=2,
            )
        )
        staff_topic.grant_publish(self.alert_handler)
        security_topic.grant_publish(self.alert_handler)
        safety_topic.grant_publish(self.alert_handler)
        alerts_table.grant_write_data(self.alert_handler)

        # --- dashboard-push ---
        self.dashboard_push = lambda_.Function(self, "DashboardPush",
            function_name="demo-dashboard-push",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(_LAMBDAS_DIR, "dashboard_push"),
                exclude=["tests", "__pycache__", "*.pyc", "pyproject.toml"],
            ),
            timeout=Duration.seconds(60),
        )
        self.dashboard_push.add_event_source(
            event_sources.DynamoEventSource(alerts_table,
                starting_position=lambda_.StartingPosition.LATEST,
                batch_size=5, retry_attempts=2,
            )
        )
        # iot:Publish scoped to the demo topic namespace (dashboard_push only
        # fans DynamoDB-stream alerts out to demo/* topics).
        self.dashboard_push.add_to_role_policy(
            iam.PolicyStatement(
                actions=["iot:Publish"],
                resources=[f"arn:aws:iot:{self.region}:{self.account}:topic/demo/*"],
            )
        )
        # iot:DescribeEndpoint requires "*" by API design (no resource-level scope).
        self.dashboard_push.add_to_role_policy(
            iam.PolicyStatement(actions=["iot:DescribeEndpoint"], resources=["*"])
        )

        # --- rest-api ---
        self.rest_api_fn = lambda_.Function(self, "RestApi",
            function_name="demo-rest-api",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(_LAMBDAS_DIR, "rest_api"),
                exclude=["tests", "__pycache__", "*.pyc", "pyproject.toml"],
            ),
            timeout=Duration.seconds(30),
            environment={
                "EVENTS_TABLE_NAME": events_table.table_name,
                "COUNTS_TABLE_NAME": counts_table.table_name,
                "ALERTS_TABLE_NAME": alerts_table.table_name,
            },
        )
        events_table.grant_read_data(self.rest_api_fn)
        counts_table.grant_read_data(self.rest_api_fn)
        alerts_table.grant_read_data(self.rest_api_fn)

        # --- cameras Lambda (KVS ListStreams + GetHLSStreamingSessionURL) ---
        self.cameras_fn = lambda_.Function(self, "CamerasApi",
            function_name="demo-cameras-api",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(_LAMBDAS_DIR, "cameras"),
                exclude=["tests", "__pycache__", "*.pyc", "pyproject.toml"],
            ),
            timeout=Duration.seconds(30),
            environment={
                # Phase B: covers demo-nvr-*, demo-street-*, demo-booth-*.
                # "demo-" is a safe umbrella because all
                # demo KVS streams use this prefix.
                "STREAM_PREFIX": "demo-",
                # 1 hour session TTL matches StreetHlsPlayer's 55-minute
                # setInterval re-issue cadence. 5 minutes caused hls.js to
                # hammer KVS with 400 ClientLimitExceeded loops whenever a
                # playlist refresh fell past the token expiry.
                "HLS_EXPIRES_IN_SECONDS": "3600",
            },
        )
        # Scope KVS to the demo-* stream namespace (STREAM_PREFIX="demo-").
        # ListStreams is an account-level list API with no per-stream resource,
        # so it must stay on "*" in its own statement; the stream-scoped actions
        # (Describe / GetDataEndpoint / GetHLSStreamingSessionURL / ListFragments)
        # are bound to arn:...:stream/demo-*.
        self.cameras_fn.add_to_role_policy(
            iam.PolicyStatement(
                actions=["kinesisvideo:ListStreams"],
                resources=["*"],  # requires * by API design (list has no resource)
            )
        )
        self.cameras_fn.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "kinesisvideo:DescribeStream",
                    "kinesisvideo:GetDataEndpoint",
                    "kinesisvideo:GetHLSStreamingSessionURL",
                    "kinesisvideo:ListFragments",
                ],
                resources=[
                    f"arn:aws:kinesisvideo:{self.region}:{self.account}:stream/demo-*",
                ],
            )
        )

        # --- admin Lambda (NVR control plane) ---
        self.admin_fn = lambda_.Function(self, "AdminApi",
            function_name="demo-admin-api",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(_LAMBDAS_DIR, "admin"),
                exclude=["tests", "__pycache__", "*.pyc", "pyproject.toml"],
            ),
            timeout=Duration.seconds(30),
            environment={
                "THING_GROUP_NAME": thing_group_name,
                "EVENTS_TABLE_NAME": events_table.table_name,
                "COUNTS_TABLE_NAME": counts_table.table_name,
            },
        )
        # Scope IoT Job + Greengrass deployment writes.
        #  - iot:*Job* → job/demo-* (all our jobs are demo-prefixed).
        #  - greengrass:CreateDeployment/CancelDeployment → the NVR thing group
        #    ARN (deployments target this group).
        self.admin_fn.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "iot:DescribeJob",
                    "iot:DescribeJobExecution",
                    "iot:CreateJob",
                    "iot:CancelJob",
                    "iot:TagResource",
                ],
                resources=[
                    f"arn:aws:iot:{self.region}:{self.account}:job/demo-*",
                ],
            )
        )
        self.admin_fn.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "greengrass:CreateDeployment",
                    "greengrass:CancelDeployment",
                ],
                resources=[
                    f"arn:aws:iot:{self.region}:{self.account}:thinggroup/{thing_group_name}",
                ],
            )
        )
        self.admin_fn.add_to_role_policy(
            iam.PolicyStatement(
                # requires * by API design: DescribeThingGroup / ListDeployments
                # are read/list APIs, and GetDeployment targets a deploymentId
                # ARN not known in advance.
                actions=[
                    "iot:DescribeThingGroup",
                    "greengrass:ListDeployments",
                    "greengrass:GetDeployment",
                ],
                resources=["*"],
            )
        )
        # Phase B: NVR control endpoints — EC2 reboot + GG redeploy.
        # DescribeInstances is a read-only list API with no per-instance
        # resource, so it must stay on "*". RebootInstances is scoped to the
        # instance ARN pattern (the handler additionally allowlists by Name tag).
        self.admin_fn.add_to_role_policy(iam.PolicyStatement(
            actions=["ec2:DescribeInstances"],
            resources=["*"],  # requires * by API design (describe has no resource)
        ))
        self.admin_fn.add_to_role_policy(iam.PolicyStatement(
            actions=["ec2:RebootInstances"],
            resources=[
                f"arn:aws:ec2:{self.region}:{self.account}:instance/*",
            ],
        ))
        self.admin_fn.add_to_role_policy(iam.PolicyStatement(
            actions=["sts:GetCallerIdentity"],
            resources=["*"],
        ))
        events_table.grant_read_data(self.admin_fn)
        counts_table.grant_read_data(self.admin_fn)

        # --- admin_cameras Lambda (RTSP CRUD + IoT publish) ---
        self.admin_cameras_fn = lambda_.Function(
            self, "AdminCamerasFn",
            function_name="demo-admin-cameras-api",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(
                os.path.join(_LAMBDAS_DIR, "admin_cameras")
            ),
            timeout=Duration.seconds(10),
            memory_size=256,
        )
        self.admin_cameras_fn.add_to_role_policy(iam.PolicyStatement(
            actions=["ssm:GetParameter", "ssm:GetParameters", "ssm:PutParameter"],
            resources=[
                f"arn:aws:ssm:{self.region}:{self.account}:parameter/demo/nvr/live/rtsp/*",
                f"arn:aws:ssm:{self.region}:{self.account}:parameter/demo/nvr/recorded/rtsp/*",
            ],
        ))
        self.admin_cameras_fn.add_to_role_policy(iam.PolicyStatement(
            actions=["iot:Publish"],
            resources=[
                f"arn:aws:iot:{self.region}:{self.account}:topic/demo/nvr/*",
            ],
        ))

        # --- ffmpeg Layer (정적 ffmpeg, MP4 remux) ---
        # 원래 street-narrator 전용이었으나 v2에서 remux가 VLM Gateway로 이관되어
        # 이제 Gateway가 이 layer를 사용한다(아래 demo-vlm-gateway 정의 참조).
        _FFMPEG_LAYER_DIR = os.path.join(
            os.path.dirname(__file__), "..", "layers", "ffmpeg"
        )
        narrator_ffmpeg_layer = lambda_.LayerVersion(
            self, "StreetNarratorFfmpegLayer",
            layer_version_name="demo-ffmpeg-narrator",
            code=lambda_.Code.from_asset(_FFMPEG_LAYER_DIR),
            compatible_runtimes=[lambda_.Runtime.PYTHON_3_12],
            compatible_architectures=[lambda_.Architecture.X86_64],
            description="Static ffmpeg for VLM Gateway MKV/fragmented-MP4 → MP4 remux",
        )

        # --- street-narrator Lambda (v2: VLM Gateway 위임 shim) ---
        # 이력: 1.0.x는 Pegasus를 직접 호출(ffmpeg remux + bedrock:InvokeModel)했다.
        # v2에서 모든 VLM 호출이 demo-vlm-gateway 단일 관문을 거치도록 통합되어,
        # 이 Lambda는 엣지(street.analyze)가 이름으로 Direct Invoke하는 진입점만
        # 유지하고 분석은 Gateway로 동기 위임한다(option B, 엣지 재배포 불필요).
        # → ffmpeg layer / bedrock 권한 / Pegasus env 모두 Gateway로 이관.
        self.street_narrator_fn = lambda_.Function(self, "StreetNarrator",
            function_name="demo-street-narrator",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.lambda_handler",
            code=lambda_.Code.from_asset(
                os.path.join(_LAMBDAS_DIR, "street_narrator"),
                exclude=["tests", "__pycache__", "*.pyc", "pyproject.toml"],
            ),
            memory_size=256,
            # Gateway가 자체 30s 타임아웃을 가지므로, 동기 위임이 Gateway 완료 전에
            # 끊기지 않도록 그보다 길게(35s) 둔다.
            timeout=Duration.seconds(35),
            # Pegasus 1.2는 동시 호출을 거부한다(경험적으로 2 concurrent ~70% 실패,
            # serial 0%). narrator가 reserved=1로 직렬화되고 Gateway 호출을 동기로
            # 블로킹하므로, 영상→Pegasus 경로가 한 번에 하나만 진행된다(보장 유지).
            reserved_concurrent_executions=1,
            environment={
                "GATEWAY_FUNCTION_NAME": "demo-vlm-gateway",
            },
        )
        # v2: Bedrock 직접 호출 권한 제거(Step 9c). 대신 Gateway를 호출한다.
        # SECURITY-06: 특정 함수 ARN 스코프(Resource '*' 금지).
        self.street_narrator_fn.add_to_role_policy(
            iam.PolicyStatement(
                actions=["lambda:InvokeFunction"],
                resources=[
                    f"arn:aws:lambda:{self.region}:{self.account}:function:demo-vlm-gateway",
                ],
            )
        )
        # cmd/narrate 디스패치 + C-04 degraded 폴백 publish(Gateway 위임 실패 시
        # 대시보드 침묵 금지). narrative 정상 publish는 이제 Gateway 소유.
        self.street_narrator_fn.add_to_role_policy(
            iam.PolicyStatement(
                actions=["iot:Publish"],
                resources=[
                    f"arn:aws:iot:{self.region}:{self.account}:topic/demo/*/street/narrative",
                    f"arn:aws:iot:{self.region}:{self.account}:topic/demo/*/cmd/narrate",
                ],
            )
        )

        # --- v2 VLM Gateway (Unit A): 모든 VLM 호출의 단일 관문 ---
        # vlm_shared Layer: 파서/DTO/프롬프트/remux (street_narrator·zones_calibrator도 향후 공유).
        _VLM_SHARED_LAYER_DIR = os.path.join(
            os.path.dirname(__file__), "..", "..", "cloud", "layers", "vlm_shared"
        )
        vlm_shared_layer = lambda_.LayerVersion(
            self, "VlmSharedLayer",
            layer_version_name="demo-vlm-shared",
            code=lambda_.Code.from_asset(_VLM_SHARED_LAYER_DIR),
            compatible_runtimes=[lambda_.Runtime.PYTHON_3_12],
            description="vlm_shared: parsers/DTOs/prompts/media for VLM Gateway",
        )

        if vlm_usage_table is not None:
            self.vlm_gateway_fn = lambda_.Function(self, "VlmGateway",
                function_name="demo-vlm-gateway",
                runtime=lambda_.Runtime.PYTHON_3_12,
                handler="handler.lambda_handler",
                code=lambda_.Code.from_asset(
                    os.path.join(_LAMBDAS_DIR, "vlm_gateway"),
                    exclude=["tests", "__pycache__", "*.pyc", "pyproject.toml"],
                ),
                memory_size=1024,
                timeout=Duration.seconds(30),
                # NA1: on-demand concurrency (지연 최소화). 비용 천장은 QuotaManager(B)+알람.
                layers=[vlm_shared_layer, narrator_ffmpeg_layer],
                environment={
                    "USAGE_TABLE": vlm_usage_table.table_name,
                    "FFMPEG_BIN": "/opt/bin/ffmpeg",
                },
            )
            # SECURITY-06: 모델 ARN 스코프만 (Resource '*' 금지). Pegasus/Claude.
            self.vlm_gateway_fn.add_to_role_policy(
                iam.PolicyStatement(
                    actions=["bedrock:InvokeModel"],
                    resources=[
                        f"arn:aws:bedrock:{self.region}::foundation-model/twelvelabs.pegasus-1-2-v1:0",
                        f"arn:aws:bedrock:{self.region}::foundation-model/anthropic.claude-sonnet-4-6*",
                        f"arn:aws:bedrock:{self.region}:{self.account}:inference-profile/global.anthropic.claude-sonnet-4-6",
                        f"arn:aws:bedrock:{self.region}::foundation-model/apac.anthropic.claude-haiku-4-5-*",
                        f"arn:aws:bedrock:{self.region}:{self.account}:inference-profile/apac.anthropic.claude-haiku-4-5-*",
                    ],
                )
            )
            self.vlm_gateway_fn.add_to_role_policy(
                iam.PolicyStatement(
                    actions=["iot:Publish"],
                    resources=[
                        f"arn:aws:iot:{self.region}:{self.account}:topic/demo/*/street/narrative",
                        f"arn:aws:iot:{self.region}:{self.account}:topic/demo/*/street/model_cost",
                    ],
                )
            )
            self.vlm_gateway_fn.add_to_role_policy(
                iam.PolicyStatement(
                    actions=["ssm:GetParameter"],
                    resources=[f"arn:aws:ssm:{self.region}:{self.account}:parameter/demo/vlm/*"],
                )
            )
            vlm_usage_table.grant_write_data(self.vlm_gateway_fn)

            # cost-aggregator: demo-vlm-usage Stream → model_cost publish (IA3)
            self.vlm_cost_aggregator_fn = lambda_.Function(self, "VlmCostAggregator",
                function_name="demo-vlm-cost-aggregator",
                runtime=lambda_.Runtime.PYTHON_3_12,
                handler="handler.lambda_handler",
                code=lambda_.Code.from_asset(
                    os.path.join(_LAMBDAS_DIR, "vlm_cost_aggregator"),
                    exclude=["tests", "__pycache__", "*.pyc", "pyproject.toml"],
                ),
                timeout=Duration.seconds(30),
            )
            self.vlm_cost_aggregator_fn.add_event_source(
                event_sources.DynamoEventSource(vlm_usage_table,
                    starting_position=lambda_.StartingPosition.LATEST,
                    batch_size=25, retry_attempts=2,
                )
            )
            self.vlm_cost_aggregator_fn.add_to_role_policy(
                iam.PolicyStatement(
                    actions=["iot:Publish"],
                    resources=[f"arn:aws:iot:{self.region}:{self.account}:topic/demo/*/street/model_cost"],
                )
            )

        # API Gateway
        # The browser-facing routes are IAM (SigV4) authorized (see below) and
        # /admin sits behind a Cognito user pool. Stage-level throttling caps
        # the blast radius of the paid VLM endpoints and the live-video /
        # analytics routes (financial-DoS / abuse mitigation). For production,
        # move the SPA from a guest identity to an authenticated one and add
        # AWS WAF rate rules — see README "Security posture".
        self.api = apigateway.RestApi(self, "DashboardApi",
            rest_api_name="demo-dashboard-api",
            deploy_options=apigateway.StageOptions(
                throttling_rate_limit=20,
                throttling_burst_limit=40,
            ),
            default_cors_preflight_options=apigateway.CorsOptions(
                allow_origins=apigateway.Cors.ALL_ORIGINS,
                allow_methods=apigateway.Cors.ALL_METHODS,
                allow_headers=["Content-Type", "Authorization"],
            ),
        )
        # The browser-facing routes below use IAM (SigV4) auth so an
        # anonymous caller cannot trigger paid Bedrock calls or read live
        # video / analytics. The kiosk SPA already runs as a Cognito **guest**
        # identity (used for MQTT/KVS); it now signs these execute-api requests
        # with those temporary guest credentials. The guest role is granted
        # execute-api:Invoke on this API (see DemoDashboard GuestRole). Admin
        # routes remain behind the Cognito user-pool authorizer.
        _IAM_AUTH = apigateway.AuthorizationType.IAM

        # Explicit cameras routes first so the root proxy doesn't swallow them
        cameras_res = self.api.root.add_resource("cameras")
        cameras_integration = apigateway.LambdaIntegration(self.cameras_fn)
        cameras_res.add_method("GET", cameras_integration, authorization_type=_IAM_AUTH)
        stream_res = cameras_res.add_resource("{stream_name}")
        stream_res.add_resource("hls").add_method(
            "GET", cameras_integration, authorization_type=_IAM_AUTH,
        )

        # --- street narrative route (IAM/SigV4 auth; triggers paid Bedrock) ---
        narrator_integration = apigateway.LambdaIntegration(self.street_narrator_fn)
        street_res = self.api.root.add_resource("street")
        street_res.add_resource("narrative").add_method(
            "POST", narrator_integration, authorization_type=_IAM_AUTH,
        )

        cloudwatch.Alarm(self, "StreetNarratorHighInvocations",
            alarm_name="demo-street-narrator-high-invocations",
            metric=self.street_narrator_fn.metric_invocations(
                period=Duration.minutes(30),
                statistic="Sum",
            ),
            threshold=600,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
            alarm_description="narrator invocations exceeded runaway-loop threshold",
        )
        cloudwatch.Alarm(self, "StreetNarratorErrors",
            alarm_name="demo-street-narrator-errors",
            metric=self.street_narrator_fn.metric_errors(
                period=Duration.minutes(5),
                statistic="Sum",
            ),
            threshold=5,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
            alarm_description="narrator errors spiked — Gateway 위임 실패 또는 IoT publish 이슈",
        )

        # --- Admin routes (Cognito authorizer) ---
        if admin_user_pool is not None:
            authorizer = apigateway.CognitoUserPoolsAuthorizer(
                self, "AdminAuthorizer",
                cognito_user_pools=[admin_user_pool],
                identity_source="method.request.header.Authorization",
            )
            admin_integration = apigateway.LambdaIntegration(self.admin_fn)
            admin_res = self.api.root.add_resource("admin")
            nvr_res = admin_res.add_resource("nvr")

            def _auth_method(res, method):
                res.add_method(
                    method, admin_integration,
                    authorizer=authorizer,
                    authorization_type=apigateway.AuthorizationType.COGNITO,
                )

            config_res = nvr_res.add_resource("config")
            _auth_method(config_res, "GET")
            _auth_method(config_res, "PUT")

            deployments_res = nvr_res.add_resource("deployments")
            _auth_method(deployments_res, "GET")

            deployment_res = nvr_res.add_resource("deployment").add_resource(
                "{deploymentId}"
            )
            _auth_method(deployment_res, "GET")

            presets_res = nvr_res.add_resource("presets")
            _auth_method(presets_res, "GET")
            preset_name_res = presets_res.add_resource("{name}")
            preset_apply_res = preset_name_res.add_resource("apply")
            _auth_method(preset_apply_res, "POST")

            events_res = nvr_res.add_resource("events").add_resource("counts")
            _auth_method(events_res, "GET")

            # Phase B: NVR Control plane (EC2 reboot, Greengrass redeploy).
            nvr_control_res = admin_res.add_resource("nvr-control")
            _auth_method(nvr_control_res, "GET")
            nvr_reboot_res = nvr_control_res.add_resource("reboot")
            _auth_method(nvr_reboot_res, "POST")
            nvr_deploy_res = nvr_control_res.add_resource("deploy")
            _auth_method(nvr_deploy_res, "POST")

            admin_cameras_integration = apigateway.LambdaIntegration(self.admin_cameras_fn)
            admin_cameras_res = admin_res.add_resource("cameras")
            admin_cameras_res.add_method(
                "GET", admin_cameras_integration,
                authorizer=authorizer,
                authorization_type=apigateway.AuthorizationType.COGNITO,
            )
            admin_camera_item = admin_cameras_res.add_resource("{name}")
            admin_camera_rtsp = admin_camera_item.add_resource("rtsp")
            admin_camera_rtsp.add_method(
                "PUT", admin_cameras_integration,
                authorizer=authorizer,
                authorization_type=apigateway.AuthorizationType.COGNITO,
            )

            # --- zones_calibrator Lambda (Bedrock vision + Greengrass deploy) ---
            zones_calibrator_fn = lambda_.Function(
                self, "ZonesCalibrator",
                runtime=lambda_.Runtime.PYTHON_3_11,
                handler="handler.lambda_handler",
                code=lambda_.Code.from_asset(
                    os.path.join(os.path.dirname(__file__), "..", "..",
                                 "cloud", "lambdas", "zones_calibrator")
                ),
                timeout=Duration.seconds(30),
                memory_size=512,
                environment={
                    "THING_GROUP_ARN": (
                        f"arn:aws:iot:{self.region}:{self.account}:"
                        f"thinggroup/{thing_group_name}"
                    ),
                    "SNAPSHOT_BUCKET": artifacts_bucket_name(self.account, self.region),
                },
                log_retention=logs.RetentionDays.ONE_WEEK,
            )
            # Claude Sonnet 4.6 is invoked via a cross-region inference
            # profile, so we need both the profile arn (account-scoped) and
            # the underlying foundation-model arns (region-wildcard).
            zones_calibrator_fn.add_to_role_policy(iam.PolicyStatement(
                actions=["bedrock:InvokeModel"],
                resources=[
                    f"arn:aws:bedrock:{self.region}:{self.account}:inference-profile/global.anthropic.claude-sonnet-4-6",
                    "arn:aws:bedrock:*::foundation-model/anthropic.claude-sonnet-4-6*",
                ],
            ))
            # Scope the scopeable writes.
            #  - greengrass:CreateDeployment → the NVR thing group ARN.
            #  - iot:CreateJob/DescribeJob → job/demo-* (Greengrass deployments
            #    are backed by demo-prefixed IoT Jobs; without these we get
            #    AccessDeniedException on the underlying job arn).
            zones_calibrator_fn.add_to_role_policy(iam.PolicyStatement(
                actions=["greengrass:CreateDeployment"],
                resources=[
                    f"arn:aws:iot:{self.region}:{self.account}:thinggroup/{thing_group_name}",
                ],
            ))
            zones_calibrator_fn.add_to_role_policy(iam.PolicyStatement(
                actions=[
                    "iot:DescribeJob",
                    "iot:CreateJob",
                ],
                resources=[
                    f"arn:aws:iot:{self.region}:{self.account}:job/demo-*",
                ],
            ))
            zones_calibrator_fn.add_to_role_policy(iam.PolicyStatement(
                # requires * by API design: ListDeployments is a list API,
                # GetDeployment targets a deploymentId ARN not known in advance,
                # and DescribeThingGroup is a read API.
                actions=[
                    "greengrass:ListDeployments",
                    "greengrass:GetDeployment",
                    "iot:DescribeThingGroup",
                ],
                resources=["*"],
            ))
            # Read the latest pre-overlay raw frame the edge component
            # uploads to s3://{SNAPSHOT_BUCKET}/snapshots/{thing}/latest.jpg
            zones_calibrator_fn.add_to_role_policy(iam.PolicyStatement(
                actions=["s3:GetObject"],
                resources=[
                    # nosemgrep: string-concat-in-list -- intentional single-ARN line wrap (one element)
                    "arn:aws:s3:::"
                    f"{artifacts_bucket_name(self.account, self.region)}/snapshots/*",
                ],
            ))

            zones_integration = apigateway.LambdaIntegration(zones_calibrator_fn)
            api_res = self.api.root.add_resource("api")
            zones_res = api_res.add_resource("zones")
            zones_res.add_resource("suggest").add_method(
                "POST", zones_integration,
                authorizer=authorizer,
                authorization_type=apigateway.AuthorizationType.COGNITO,
            )
            zones_res.add_resource("apply").add_method(
                "POST", zones_integration,
                authorizer=authorizer,
                authorization_type=apigateway.AuthorizationType.COGNITO,
            )
            zones_res.add_resource("snapshot").add_method(
                "POST", zones_integration,
                authorizer=authorizer,
                authorization_type=apigateway.AuthorizationType.COGNITO,
            )

        # --- v2 VLM Gateway route (IAM/SigV4 auth, 동기 분석; proxy fallback 앞에 등록) ---
        if vlm_usage_table is not None:
            vlm_integration = apigateway.LambdaIntegration(self.vlm_gateway_fn)
            vlm_res = self.api.root.add_resource("vlm")
            vlm_res.add_resource("analyze").add_method(
                "POST", vlm_integration, authorization_type=_IAM_AUTH,
            )

            cloudwatch.Alarm(self, "VlmGatewayHighInvocations",
                alarm_name="demo-vlm-gateway-high-invocations",
                metric=self.vlm_gateway_fn.metric_invocations(
                    period=Duration.minutes(30),
                    statistic="Sum",
                ),
                # on-demand이므로 비용 천장 가시화 (NA1 trade-off 보완)
                threshold=600,
                evaluation_periods=1,
                comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
                alarm_description="VLM gateway invocations exceeded budget threshold",
            )
            cloudwatch.Alarm(self, "VlmGatewayErrors",
                alarm_name="demo-vlm-gateway-errors",
                metric=self.vlm_gateway_fn.metric_errors(
                    period=Duration.minutes(5),
                    statistic="Sum",
                ),
                threshold=5,
                evaluation_periods=1,
                comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
                alarm_description="VLM gateway errors spiked — Bedrock or routing issue",
            )

        # Fallback proxy → rest_api (events/counts/alerts)
        # IAM/SigV4 auth so the analytics data routes (events, counts,
        # alerts) are not anonymously readable. Signed by the SPA's Cognito
        # guest credentials, same as the explicit routes above.
        rest_api_integration = apigateway.LambdaIntegration(self.rest_api_fn)
        proxy = self.api.root.add_proxy(
            default_integration=rest_api_integration,
            any_method=False,  # add the {proxy+} ANY method explicitly (below)
            # so the IAM authorizer is applied — add_proxy(any_method=True) does
            # not propagate default_method_options to the auto-created method.
        )
        proxy.add_method(
            "ANY",
            rest_api_integration,
            authorization_type=apigateway.AuthorizationType.IAM,
        )
        # Root path itself ("/") — protect the bare-root ANY too. add_proxy
        # already created a root ANY method with default (NONE) auth; find and
        # re-assign it to IAM at the CloudFormation layer.
        root_any = self.api.root.node.try_find_child("ANY")
        if root_any is not None:
            cfn_method = root_any.node.default_child
            # CloudFormation expects the literal "AWS_IAM" (the CDK enum .value
            # is "IAM", which the raw override would emit incorrectly).
            cfn_method.add_property_override("AuthorizationType", "AWS_IAM")
