import aws_cdk as cdk
from aws_cdk.assertions import Template

from stacks.iot_stack import IoTStack


def _template() -> Template:
    app = cdk.App()
    stack = IoTStack(app, "TestStack")
    return Template.from_stack(stack)


def test_creates_iot_thing():
    template = _template()
    template.has_resource_properties("AWS::IoT::Thing", {
        "ThingName": "demo-nvr-01",
    })


def test_creates_iot_policy():
    template = _template()
    template.resource_count_is("AWS::IoT::Policy", 1)
