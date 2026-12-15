from aws_cdk import Stack
from aws_cdk import aws_sns as sns
from constructs import Construct


class AlertStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.staff_topic = sns.Topic(
            self, "StaffAlertTopic", topic_name="demo-staff-alert"
        )
        self.security_topic = sns.Topic(
            self, "SecurityAlertTopic", topic_name="demo-security-alert"
        )
        self.safety_topic = sns.Topic(
            self, "SafetyAlertTopic", topic_name="demo-safety-alert"
        )
