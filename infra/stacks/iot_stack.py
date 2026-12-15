from aws_cdk import Stack
from aws_cdk import aws_iot as iot
from constructs import Construct


class IoTStack(Stack):
    def __init__(
        self, scope: Construct, construct_id: str, **kwargs
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # IoT Thing for NVR device
        self.thing = iot.CfnThing(
            self, "NvrThing", thing_name="demo-nvr-01"
        )

        # IoT Policy — scoped to the demo/* topic namespace.
        # Connect stays at "*" (device client-id scoping via
        # ${iot:Connection.Thing.ThingName} is possible but the demo also
        # connects with non-Thing client ids); pub/sub are constrained to the
        # demo/* topics this project actually uses:
        # demo/<thing>/<role>/+, demo/wine/+/+, demo/nvr/+/+, demo/+/booth/+.
        self.policy = iot.CfnPolicy(
            self,
            "NvrPolicy",
            policy_name="demo-nvr-policy",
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
