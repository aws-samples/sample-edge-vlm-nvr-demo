import os

import aws_cdk as cdk

from stacks import (
    AdminStack,
    AlertStack,
    BoothStack,
    DashboardStack,
    FunctionsStack,
    IoTStack,
    KvsStack,
    NetworkStack,
    NvrLiveStack,
    NvrRecordedStack,
    NvrStack,
    StorageStack,
)
from stacks.nvr_constants import (
    THING_GROUP_NAME,
    TES_ROLE_ALIAS,
    artifacts_bucket_name,
    tes_role_arn,
)

app = cdk.App()

env = cdk.Environment(
    account=os.environ.get("CDK_DEFAULT_ACCOUNT"),
    region=os.environ.get("CDK_DEFAULT_REGION", "ap-northeast-2"),
)

network_stack = NetworkStack(
    app,
    "DemoNetwork",
    ssh_key_name=app.node.try_get_context("ssh_key_name"),
    env=env,
)

storage_stack = StorageStack(app, "DemoStorage", env=env)
alert_stack = AlertStack(app, "DemoAlert", env=env)
kvs_stack = KvsStack(app, "DemoKvs", env=env)
iot_stack = IoTStack(app, "DemoIot", env=env)
admin_stack = AdminStack(app, "DemoAdmin", env=env)

# Booth — unified Cloud Agent Lambda (Bedrock + Pegasus tool-use)
booth_stack = BoothStack(
    app,
    "DemoBooth",
    booth_interactions_table=storage_stack.booth_interactions,
    env=env,
)

functions_stack = FunctionsStack(
    app,
    "DemoFunctions",
    events_table=storage_stack.events_table,
    counts_table=storage_stack.counts_table,
    alerts_table=storage_stack.alerts_table,
    vlm_usage_table=storage_stack.vlm_usage,
    staff_topic=alert_stack.staff_topic,
    security_topic=alert_stack.security_topic,
    safety_topic=alert_stack.safety_topic,
    admin_user_pool=admin_stack.user_pool,
    thing_group_name="demo-nvr-group",
    env=env,
)
functions_stack.add_dependency(admin_stack)

# Dashboard — CloudFront + S3 + Cognito + IoT Policy
dashboard_stack = DashboardStack(
    app,
    "DemoDashboard",
    api_url=functions_stack.api.url,
    # The guest role is granted execute-api:Invoke on all methods/stages
    # of the dashboard API so the SPA can SigV4-sign the (now IAM-authed)
    # public routes with its Cognito guest credentials.
    api_execute_arn=functions_stack.api.arn_for_execute_api(),
    env=env,
)
dashboard_stack.add_dependency(functions_stack)

# NVR — production Greengrass enablement (S3 artifacts + IoT Thing Group + TES role alias)
nvr_stack = NvrStack(app, "DemoNvr", env=env)

nvr_live_stack = NvrLiveStack(
    app, "DemoNvrLive",
    vpc=network_stack.vpc,
    nvr_sg=network_stack.nvr_sg,
    artifacts_bucket_name=artifacts_bucket_name(env.account, env.region),
    thing_group_name=THING_GROUP_NAME,
    tes_role_alias=TES_ROLE_ALIAS,
    tes_role_arn=tes_role_arn(env.account),
    ssh_key_name=app.node.try_get_context("ssh_key_name"),
    env=env,
)
nvr_live_stack.add_dependency(nvr_stack)
nvr_live_stack.add_dependency(network_stack)

nvr_recorded_stack = NvrRecordedStack(
    app, "DemoNvrRecorded",
    vpc=network_stack.vpc,
    cctv_sg=network_stack.cctv_sg,
    nvr_sg=network_stack.nvr_sg,
    artifacts_bucket_name=artifacts_bucket_name(env.account, env.region),
    thing_group_name=THING_GROUP_NAME,
    tes_role_alias=TES_ROLE_ALIAS,
    tes_role_arn=tes_role_arn(env.account),
    ssh_key_name=app.node.try_get_context("ssh_key_name"),
    env=env,
)
nvr_recorded_stack.add_dependency(nvr_stack)
nvr_recorded_stack.add_dependency(network_stack)

app.synth()
