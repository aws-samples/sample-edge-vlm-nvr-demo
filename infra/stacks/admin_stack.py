"""AdminStack — Cognito User Pool for the NVR admin UI.

Admin routes on the API Gateway are protected by a Cognito User Pool
authorizer (configured in FunctionsStack). This stack creates only the
pool + app client. Initial admin users are created manually via:

    aws cognito-idp admin-create-user \
      --user-pool-id <UserPoolId> \
      --username admin \
      --user-attributes Name=email,Value=admin@example.com \
      --temporary-password '<temp>'

The operator then sets a permanent password on first login.
"""

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_cognito as cognito
from constructs import Construct


class AdminStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.user_pool = cognito.UserPool(
            self,
            "AdminUserPool",
            user_pool_name="demo-nvr-admin",
            self_sign_up_enabled=False,
            sign_in_aliases=cognito.SignInAliases(username=True, email=True),
            password_policy=cognito.PasswordPolicy(
                min_length=10,
                require_digits=True,
                require_lowercase=True,
                require_uppercase=True,
                require_symbols=False,
            ),
            account_recovery=cognito.AccountRecovery.EMAIL_ONLY,
            removal_policy=RemovalPolicy.DESTROY,
        )

        self.user_pool_client = cognito.UserPoolClient(
            self,
            "AdminUserPoolClient",
            user_pool=self.user_pool,
            user_pool_client_name="demo-nvr-admin-spa",
            generate_secret=False,
            auth_flows=cognito.AuthFlow(
                user_srp=True,
                user_password=False,
                custom=False,
                admin_user_password=False,
            ),
            prevent_user_existence_errors=True,
            id_token_validity=Duration.hours(8),
            access_token_validity=Duration.hours(8),
            refresh_token_validity=Duration.days(30),
            enable_token_revocation=True,
        )

        CfnOutput(self, "AdminUserPoolId", value=self.user_pool.user_pool_id)
        CfnOutput(
            self,
            "AdminUserPoolClientId",
            value=self.user_pool_client.user_pool_client_id,
        )
        CfnOutput(
            self,
            "AdminCreateUserCommand",
            value=(
                "aws cognito-idp admin-create-user "
                f"--user-pool-id {self.user_pool.user_pool_id} "
                "--username admin "
                "--user-attributes Name=email,Value=admin@example.com "
                "--temporary-password '<CHOOSE_A_TEMP_PASSWORD>'"
            ),
            description="Run once after deploy to seed an initial admin user.",
        )
