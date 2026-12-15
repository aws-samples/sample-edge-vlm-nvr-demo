from aws_cdk import RemovalPolicy, Stack
from aws_cdk import aws_dynamodb as dynamodb
from constructs import Construct


class StorageStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.events_table = dynamodb.Table(
            self,
            "EventsTable",
            table_name="demo-events",
            partition_key=dynamodb.Attribute(
                name="camera_id", type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="timestamp", type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            stream=dynamodb.StreamViewType.NEW_AND_OLD_IMAGES,
            removal_policy=RemovalPolicy.DESTROY,
        )

        self.counts_table = dynamodb.Table(
            self,
            "CountsTable",
            table_name="demo-counts",
            partition_key=dynamodb.Attribute(
                name="line_id", type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="timestamp", type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            stream=dynamodb.StreamViewType.NEW_AND_OLD_IMAGES,
            removal_policy=RemovalPolicy.DESTROY,
        )

        self.alerts_table = dynamodb.Table(
            self,
            "AlertsTable",
            table_name="demo-alerts",
            partition_key=dynamodb.Attribute(
                name="alert_type", type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="timestamp", type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            stream=dynamodb.StreamViewType.NEW_AND_OLD_IMAGES,
            removal_policy=RemovalPolicy.DESTROY,
        )

        # Unified booth interactions table — both nvr-live and nvr-recorded
        # write here, partitioned by interaction_id which is composed from
        # the Greengrass Thing name + cycle id.
        self.booth_interactions = dynamodb.Table(
            self,
            "BoothInteractions",
            table_name="demo-booth-interactions",
            partition_key=dynamodb.Attribute(
                name="interaction_id", type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="ttl",
            removal_policy=RemovalPolicy.DESTROY,
        )

        # v2 VLM Gateway 사용량/비용 기록 테이블 (Unit A).
        # 호출당 1건(model, input_kind, 토큰/영상초, usd, latency, cascaded). 메타데이터만 —
        # 영상/이미지 바이트 저장 금지 (C-01). TTL로 자동 만료. Stream으로 cost-aggregator 트리거.
        # SECURITY-01: 신규 테이블은 명시적 암호화(AWS_MANAGED KMS).
        self.vlm_usage = dynamodb.Table(
            self,
            "VlmUsage",
            table_name="demo-vlm-usage",
            partition_key=dynamodb.Attribute(
                name="request_id", type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="ts", type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="ttl",
            stream=dynamodb.StreamViewType.NEW_IMAGE,
            encryption=dynamodb.TableEncryption.AWS_MANAGED,
            removal_policy=RemovalPolicy.DESTROY,
        )

        # Timestream 미지원 리전(ap-northeast-2) → demo-counts 테이블로 대체
        # FR-02 시계열 메트릭은 demo-counts에 저장, 대시보드에서 시간 범위 쿼리
