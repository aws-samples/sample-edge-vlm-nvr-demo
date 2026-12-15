import aws_cdk as cdk
from aws_cdk.assertions import Template

from stacks.alert_stack import AlertStack


def _template() -> Template:
    app = cdk.App()
    stack = AlertStack(app, "TestStack")
    return Template.from_stack(stack)


def test_creates_three_sns_topics():
    template = _template()
    template.resource_count_is("AWS::SNS::Topic", 3)


def test_staff_alert_topic():
    template = _template()
    template.has_resource_properties("AWS::SNS::Topic", {
        "TopicName": "demo-staff-alert",
    })


def test_security_alert_topic():
    template = _template()
    template.has_resource_properties("AWS::SNS::Topic", {
        "TopicName": "demo-security-alert",
    })


def test_safety_alert_topic():
    template = _template()
    template.has_resource_properties("AWS::SNS::Topic", {
        "TopicName": "demo-safety-alert",
    })
