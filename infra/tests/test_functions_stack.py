import aws_cdk as cdk
from aws_cdk.assertions import Template, Match
from stacks.functions_stack import FunctionsStack
from stacks.storage_stack import StorageStack
from stacks.alert_stack import AlertStack

def _template() -> Template:
    app = cdk.App()
    storage = StorageStack(app, "TestStorage")
    alert = AlertStack(app, "TestAlert")
    stack = FunctionsStack(app, "TestStack",
        events_table=storage.events_table,
        counts_table=storage.counts_table,
        alerts_table=storage.alerts_table,
        staff_topic=alert.staff_topic,
        security_topic=alert.security_topic,
        safety_topic=alert.safety_topic,
    )
    return Template.from_stack(stack)

def test_creates_lambda_functions():
    template = _template()
    # alert_handler, dashboard_push, rest_api, cameras, admin, admin_cameras,
    # street_narrator
    template.resource_count_is("AWS::Lambda::Function", 7)


def test_admin_cameras_config():
    template = _template()
    template.has_resource_properties("AWS::Lambda::Function", {
        "FunctionName": "demo-admin-cameras-api",
        "Runtime": "python3.12",
        "Handler": "handler.handler",
        "Timeout": 10,
    })

def test_alert_handler_config():
    template = _template()
    template.has_resource_properties("AWS::Lambda::Function", {
        "FunctionName": "demo-alert-handler",
        "Runtime": "python3.12",
        "Handler": "handler.handler",
        "Timeout": 60,
    })

def test_dashboard_push_config():
    template = _template()
    template.has_resource_properties("AWS::Lambda::Function", {
        "FunctionName": "demo-dashboard-push",
        "Runtime": "python3.12",
        "Handler": "handler.handler",
    })

def test_rest_api_config():
    template = _template()
    template.has_resource_properties("AWS::Lambda::Function", {
        "FunctionName": "demo-rest-api",
        "Runtime": "python3.12",
        "Handler": "handler.handler",
    })

def test_creates_api_gateway():
    template = _template()
    template.resource_count_is("AWS::ApiGateway::RestApi", 1)
    template.has_resource_properties("AWS::ApiGateway::RestApi", {
        "Name": "demo-dashboard-api",
    })

def test_alert_handler_has_sns_permissions():
    template = _template()
    template.has_resource_properties("AWS::IAM::Policy", {
        "PolicyDocument": {
            "Statement": Match.array_with([
                Match.object_like({"Action": "sns:Publish"}),
            ]),
        },
    })

def test_dashboard_push_has_iot_permissions():
    template = _template()
    # iot:DescribeEndpoint requires "*" by API design; iot:Publish is scoped to
    # the demo topic namespace (no account-global publish).
    template.has_resource_properties("AWS::IAM::Policy", {
        "PolicyDocument": {
            "Statement": Match.array_with([
                Match.object_like({"Action": "iot:DescribeEndpoint"}),
            ]),
        },
    })
    template.has_resource_properties("AWS::IAM::Policy", {
        "PolicyDocument": {
            "Statement": Match.array_with([
                Match.object_like({
                    "Action": "iot:Publish",
                    "Resource": Match.object_like({
                        "Fn::Join": Match.any_value(),
                    }),
                }),
            ]),
        },
    })

def test_creates_dynamodb_event_source_mappings():
    template = _template()
    template.resource_count_is("AWS::Lambda::EventSourceMapping", 2)
