import aws_cdk as cdk
from aws_cdk.assertions import Template

from stacks.storage_stack import StorageStack


def _template() -> Template:
    app = cdk.App()
    stack = StorageStack(app, "TestStack")
    return Template.from_stack(stack)


def test_creates_five_dynamodb_tables():
    template = _template()
    # events / counts / alerts / booth_interactions / vlm_usage
    template.resource_count_is("AWS::DynamoDB::Table", 5)


def test_booth_interactions_unified_table_exists():
    template = _template()
    template.has_resource_properties("AWS::DynamoDB::Table", {
        "TableName": "demo-booth-interactions",
        "KeySchema": [
            {"AttributeName": "interaction_id", "KeyType": "HASH"},
        ],
        "TimeToLiveSpecification": {
            "AttributeName": "ttl",
            "Enabled": True,
        },
    })


def test_events_table_schema():
    template = _template()
    template.has_resource_properties("AWS::DynamoDB::Table", {
        "TableName": "demo-events",
        "KeySchema": [
            {"AttributeName": "camera_id", "KeyType": "HASH"},
            {"AttributeName": "timestamp", "KeyType": "RANGE"},
        ],
        "StreamSpecification": {
            "StreamViewType": "NEW_AND_OLD_IMAGES",
        },
    })


def test_counts_table_schema():
    template = _template()
    template.has_resource_properties("AWS::DynamoDB::Table", {
        "TableName": "demo-counts",
        "KeySchema": [
            {"AttributeName": "line_id", "KeyType": "HASH"},
            {"AttributeName": "timestamp", "KeyType": "RANGE"},
        ],
        "StreamSpecification": {
            "StreamViewType": "NEW_AND_OLD_IMAGES",
        },
    })


def test_alerts_table_schema():
    template = _template()
    template.has_resource_properties("AWS::DynamoDB::Table", {
        "TableName": "demo-alerts",
        "KeySchema": [
            {"AttributeName": "alert_type", "KeyType": "HASH"},
            {"AttributeName": "timestamp", "KeyType": "RANGE"},
        ],
        "StreamSpecification": {
            "StreamViewType": "NEW_AND_OLD_IMAGES",
        },
    })


def test_all_tables_use_pay_per_request():
    template = _template()
    tables = template.find_resources("AWS::DynamoDB::Table")
    for logical_id, resource in tables.items():
        assert resource["Properties"]["BillingMode"] == "PAY_PER_REQUEST", (
            f"{logical_id} should use PAY_PER_REQUEST"
        )


