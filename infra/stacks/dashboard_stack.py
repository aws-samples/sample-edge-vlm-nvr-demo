"""DashboardStack — CloudFront + S3 + Cognito Identity Pool + IoT Policy.

Serves the Vite SPA as static files behind CloudFront (OAC to a private S3
bucket) and wires up a Cognito Identity Pool so the browser can obtain
temporary AWS credentials for IoT Core MQTT over WSS.

Outputs:
    DashboardBucketName    — bucket holding the SPA + pre-recorded assets
    DashboardUrl           — https://<cloudfront>
    IdentityPoolId         — passed to VITE_COGNITO_IDENTITY_POOL_ID
    IotEndpoint            — VITE_IOT_ENDPOINT
"""

from aws_cdk import CfnOutput, RemovalPolicy, Stack
from aws_cdk import aws_cloudfront as cloudfront
from aws_cdk import aws_cloudfront_origins as origins
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_iam as iam
from aws_cdk import aws_iot as iot
from aws_cdk import aws_s3 as s3
from aws_cdk import custom_resources as cr
from constructs import Construct


class DashboardStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        api_url: str,
        api_execute_arn: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # --- S3 bucket for SPA + assets ---
        bucket = s3.Bucket(
            self,
            "DashboardBucket",
            bucket_name=f"demo-dashboard-{self.account}-{self.region}",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
            cors=[
                s3.CorsRule(
                    allowed_methods=[s3.HttpMethods.GET, s3.HttpMethods.HEAD],
                    allowed_origins=["*"],
                    allowed_headers=["*"],
                )
            ],
        )

        # --- CloudFront distribution with OAC ---
        oac = cloudfront.S3OriginAccessControl(self, "OAC")
        s3_origin = origins.S3BucketOrigin.with_origin_access_control(
            bucket, origin_access_control=oac
        )

        distribution = cloudfront.Distribution(
            self,
            "Distribution",
            comment="Vision Demo dashboard",
            default_root_object="index.html",
            default_behavior=cloudfront.BehaviorOptions(
                origin=s3_origin,
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                allowed_methods=cloudfront.AllowedMethods.ALLOW_GET_HEAD,
                cache_policy=cloudfront.CachePolicy.CACHING_OPTIMIZED,
                compress=True,
            ),
            # SPA fallback
            error_responses=[
                cloudfront.ErrorResponse(
                    http_status=403,
                    response_http_status=200,
                    response_page_path="/index.html",
                    ttl=None,
                ),
                cloudfront.ErrorResponse(
                    http_status=404,
                    response_http_status=200,
                    response_page_path="/index.html",
                    ttl=None,
                ),
            ],
        )

        # --- Cognito Identity Pool (unauthenticated guest) ---
        # allow_classic_flow=True: Cognito's enhanced flow silently injects a
        # service allowlist into the STS session it issues. kinesisvideo is
        # not on that list, so every KVS WebRTC viewer call comes back as
        # AccessDenied even when the role policy clearly grants the action.
        # Classic flow (GetOpenIdToken + AssumeRoleWithWebIdentity) bypasses
        # the allowlist, so the role policy alone governs access.
        identity_pool = cognito.CfnIdentityPool(
            self,
            "IdentityPool",
            identity_pool_name="demo_dashboard_guest",
            allow_unauthenticated_identities=True,
            allow_classic_flow=True,
        )

        guest_role = iam.Role(
            self,
            "GuestRole",
            assumed_by=iam.FederatedPrincipal(
                federated="cognito-identity.amazonaws.com",
                conditions={
                    "StringEquals": {
                        "cognito-identity.amazonaws.com:aud": identity_pool.ref,
                    },
                    "ForAnyValue:StringLike": {
                        "cognito-identity.amazonaws.com:amr": "unauthenticated",
                    },
                },
                assume_role_action="sts:AssumeRoleWithWebIdentity",
            ),
        )

        # IoT permissions for unauthenticated Cognito guests. Demo scale —
        # single tenant / account, kiosk browsers only. Two gotchas drove the
        # wide-open policy below:
        #
        # 1) `${cognito-identity.amazonaws.com:sub}` only substitutes for
        #    *authenticated* identities. With guest (unauth) identities the
        #    variable stays as a literal string so any iot:Connect resource
        #    scoped with it denies every MQTT CONNECT — observed as
        #    AUTHORIZATION_FAILURE in AWSIotLogsV2.
        # 2) IoT's MQTT wildcard (`+`) does not line up cleanly with IAM ARN
        #    scoping for topic filters; partial scopes keep denying valid
        #    subscribes. Opening at the IAM layer and relying on the attached
        #    IoT policy (+ single-account/CloudFront-only reach) for the actual
        #    guardrail is the pragmatic trade for the booth demo.
        # For Cognito-guest MQTT over WSS (SigV4), AWS IoT authorizes
        # against BOTH this IAM role policy AND the attached IoT policy
        # (intersection) — so Connect/Subscribe/Receive must remain granted here
        # or every subscribe fails. Narrowing to the demo/* topic namespace at
        # the IAM layer re-introduces the MQTT-wildcard vs IAM-ARN mismatch noted
        # above (partial topicfilter scopes deny valid subscribes), and the
        # actual topic guardrail already lives in the attached IoT policy
        # (topic/demo/* + topicfilter/demo/*). We therefore keep the actions but
        # bind them to this account/region (client/topicfilter/topic ARNs)
        # instead of a global "*".
        guest_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "iot:Connect",
                    "iot:Subscribe",
                    "iot:Receive",
                ],
                resources=[
                    f"arn:aws:iot:{self.region}:{self.account}:client/*",
                    f"arn:aws:iot:{self.region}:{self.account}:topicfilter/*",
                    f"arn:aws:iot:{self.region}:{self.account}:topic/*",
                ],
            )
        )
        # Publish is scoped to the demo/* namespace so an anonymous
        # guest can't publish to arbitrary MQTT topics (message spoofing). The
        # dashboard only publishes the booth trigger under demo/wine/...;
        # Connect/Subscribe/Receive stay at "*" for the reasons noted above.
        guest_role.add_to_policy(
            iam.PolicyStatement(
                actions=["iot:Publish"],
                resources=[f"arn:aws:iot:{self.region}:{self.account}:topic/demo/*"],
            )
        )
        # KVS WebRTC viewer permissions for the Street page.
        # Demo scale — single tenant, kiosk browsers only.
        # The viewer connects to per-thing/role signaling channels named
        # `nvr-<env>-<role>-signaling` (see dashboard/src/env/topology.ts) plus
        # `demo-*` channels, so a single name-prefix ARN can't cover the
        # inventory (and lazily-created channels aren't known at synth time).
        # We therefore bind to any signaling channel in THIS account/region
        # instead of a global "*" — a real narrowing without breaking the
        # nvr-*-signaling / demo-* channel names.
        guest_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "kinesisvideo:DescribeSignalingChannel",
                    "kinesisvideo:GetSignalingChannelEndpoint",
                    "kinesisvideo:GetIceServerConfig",
                    "kinesisvideo:ConnectAsViewer",
                ],
                resources=[
                    f"arn:aws:kinesisvideo:{self.region}:{self.account}:channel/*",
                ],
            )
        )
        guest_role.add_to_policy(
            iam.PolicyStatement(
                actions=["iot:DescribeEndpoint"],
                resources=["*"],
            )
        )
        # AttachPolicy (v2) silently no-ops for Cognito Identity principals
        # (returns 200 but the IoT policy is never attached → every MQTT
        # CONNECT fails with close 1005). AttachPrincipalPolicy is the legacy
        # v1 API that actually binds an IoT policy to a Cognito identity and
        # is still exposed by AWS SDK v3.
        #
        # iot:AttachPolicy (v2) supports resource-level scoping (the policy
        # ARN), so it stays account-scoped.
        guest_role.add_to_policy(
            iam.PolicyStatement(
                actions=["iot:AttachPolicy"],
                # Account-scoped. The SPA only attaches
                # demo-dashboard-iot-policy to its own Cognito identity.
                resources=[f"arn:aws:iot:{self.region}:{self.account}:*"],
            )
        )
        # iot:AttachPrincipalPolicy (legacy v1) does NOT support resource-level
        # permissions — the request resource is the Cognito identity id, not an
        # IoT ARN, so ANY scoped ARN denies the call. It must be granted on "*".
        guest_role.add_to_policy(
            iam.PolicyStatement(
                actions=["iot:AttachPrincipalPolicy"],
                resources=["*"],
            )
        )
        # Allow the guest to SigV4-sign calls to the IAM-authed
        # dashboard API routes (/cameras, /street/narrative, /vlm/analyze,
        # events/counts/alerts). Scoped to this API's execute-api ARN.
        if api_execute_arn is not None:
            guest_role.add_to_policy(
                iam.PolicyStatement(
                    actions=["execute-api:Invoke"],
                    resources=[api_execute_arn],
                )
            )

        cognito.CfnIdentityPoolRoleAttachment(
            self,
            "IdentityPoolRoles",
            identity_pool_id=identity_pool.ref,
            roles={"unauthenticated": guest_role.role_arn},
        )

        # --- IoT Policy (attached to Cognito identity via AttachPolicy) ---
        # Pub/sub scoped to the demo/* namespace (all topics this
        # project uses live under demo/...). Connect stays at "*" because the
        # browser's MQTT client id is not derived from the Cognito identity,
        # so client-id ARN scoping would deny valid CONNECTs.
        iot_policy = iot.CfnPolicy(
            self,
            "DashboardIotPolicy",
            policy_name="demo-dashboard-iot-policy",
            policy_document={
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": "iot:Connect",
                        "Resource": "*",
                    },
                    {
                        "Effect": "Allow",
                        "Action": ["iot:Publish", "iot:Receive"],
                        "Resource": f"arn:aws:iot:{self.region}:{self.account}:topic/demo/*",
                    },
                    {
                        "Effect": "Allow",
                        "Action": "iot:Subscribe",
                        "Resource": f"arn:aws:iot:{self.region}:{self.account}:topicfilter/demo/*",
                    },
                ],
            },
        )

        # --- Lookup IoT Data ATS endpoint (for SPA env injection) ---
        describe_endpoint = cr.AwsCustomResource(
            self,
            "DescribeIotEndpoint",
            on_update=cr.AwsSdkCall(
                service="Iot",
                action="describeEndpoint",
                parameters={"endpointType": "iot:Data-ATS"},
                physical_resource_id=cr.PhysicalResourceId.of("iot-data-ats-endpoint"),
            ),
            policy=cr.AwsCustomResourcePolicy.from_sdk_calls(
                resources=cr.AwsCustomResourcePolicy.ANY_RESOURCE,
            ),
        )
        iot_endpoint = describe_endpoint.get_response_field("endpointAddress")

        # --- Outputs ---
        self.bucket = bucket
        self.distribution = distribution
        self.identity_pool_id = identity_pool.ref
        self.iot_policy_name = iot_policy.policy_name
        self.iot_endpoint = iot_endpoint

        CfnOutput(self, "DashboardBucketName", value=bucket.bucket_name)
        CfnOutput(
            self,
            "DashboardUrl",
            value=f"https://{distribution.distribution_domain_name}",
        )
        # deploy-dashboard.sh consumes this as CF_DISTRIBUTION_ID.
        CfnOutput(self, "DistributionId", value=distribution.distribution_id)
        CfnOutput(self, "IdentityPoolId", value=identity_pool.ref)
        CfnOutput(
            self,
            "GuestRoleArn",
            value=guest_role.role_arn,
            description="ARN passed to VITE_GUEST_ROLE_ARN; the SPA uses it "
            "with classic-flow AssumeRoleWithWebIdentity for KVS WebRTC.",
        )
        CfnOutput(self, "IotEndpoint", value=iot_endpoint)
        CfnOutput(
            self,
            "IotPolicyName",
            value=iot_policy.policy_name,
            description="Attach this to each new Cognito identity via iot:AttachPolicy",
        )
        CfnOutput(self, "ApiBaseUrl", value=api_url)
