import aws_cdk as cdk
from aws_cdk.assertions import Template

from stacks.network_stack import NetworkStack


def test_network_stack_emits_vpc_and_two_sgs():
    app = cdk.App()
    stack = NetworkStack(
        app, "DemoNetwork",
        env=cdk.Environment(account="111111111111", region="ap-northeast-2"),
    )
    template = Template.from_stack(stack)
    template.resource_count_is("AWS::EC2::VPC", 1)
    template.resource_count_is("AWS::EC2::SecurityGroup", 2)
    template.has_output("VpcId", {})
    template.has_output("CctvSgId", {})
    template.has_output("NvrSgId", {})


def test_network_stack_cctv_sg_ingress_8554_from_nvr():
    app = cdk.App()
    stack = NetworkStack(
        app, "DemoNetwork",
        env=cdk.Environment(account="111111111111", region="ap-northeast-2"),
    )
    template = Template.from_stack(stack)
    template.has_resource_properties(
        "AWS::EC2::SecurityGroupIngress",
        {"FromPort": 8554, "ToPort": 8554, "IpProtocol": "tcp"},
    )
