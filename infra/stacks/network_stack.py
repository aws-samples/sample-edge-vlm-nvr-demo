"""DemoNetwork — VPC + Security Groups shared by NvrLive / NvrRecorded.
"""
from aws_cdk import CfnOutput, Stack
from aws_cdk import aws_ec2 as ec2
from constructs import Construct


class NetworkStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        ssh_key_name: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.vpc = ec2.Vpc(
            self,
            "Vpc",
            max_azs=1,
            nat_gateways=0,
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="public",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24,
                ),
            ],
        )

        self.cctv_sg = ec2.SecurityGroup(
            self, "CctvSg", vpc=self.vpc,
            description="CCTV MediaMTX RTSP - internal RTSP from NVR",
            allow_all_outbound=True,
        )
        self.nvr_sg = ec2.SecurityGroup(
            self, "NvrSg", vpc=self.vpc,
            description="NVR Greengrass Core",
            allow_all_outbound=True,
        )
        self.cctv_sg.add_ingress_rule(
            self.nvr_sg, ec2.Port.tcp(8554), "RTSP TCP from NVR"
        )
        # SSM Session Manager is the default (and recommended) admin
        # path — no inbound SSH is opened. SSH ingress is created ONLY when the
        # operator explicitly passes an admin CIDR:
        #   cdk deploy -c ssh_ingress_cidr=<A.B.C.D/32>
        # (still gated on ssh_key_name). Without the context value we skip the
        # rule entirely rather than defaulting to 0.0.0.0/0.
        ssh_cidr = self.node.try_get_context("ssh_ingress_cidr")
        if ssh_key_name and ssh_cidr:
            ssh_peer = ec2.Peer.ipv4(ssh_cidr)
            self.cctv_sg.add_ingress_rule(
                ssh_peer, ec2.Port.tcp(22), "SSH (debug)"
            )
            self.nvr_sg.add_ingress_rule(
                ssh_peer, ec2.Port.tcp(22), "SSH (debug)"
            )

        CfnOutput(self, "VpcId", value=self.vpc.vpc_id)
        CfnOutput(self, "CctvSgId", value=self.cctv_sg.security_group_id)
        CfnOutput(self, "NvrSgId", value=self.nvr_sg.security_group_id)
