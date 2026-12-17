import asyncio
import json
from functools import lru_cache
from typing import Any

import boto3

from app.core.config import get_settings

QUEUE_NAME = "pain-pointer-jobs"
DLQ_NAME = "pain-pointer-jobs-dlq"
VISIBILITY_TIMEOUT = 600
MAX_RECEIVE_COUNT = 3


@lru_cache
def get_sqs_client() -> Any:
    settings = get_settings()
    options: dict[str, Any] = {"region_name": settings.aws_region}
    if settings.aws_endpoint_url:
        # Local SQS (ElasticMQ) accepts any credentials.
        options.update(
            endpoint_url=settings.aws_endpoint_url,
            aws_access_key_id="test",
            aws_secret_access_key="test",
        )
    return boto3.client("sqs", **options)


def ensure_queues(client: Any) -> str:
    """Create the jobs queue and its dead-letter queue if needed; return the queue URL."""
    dlq_url = client.create_queue(QueueName=DLQ_NAME)["QueueUrl"]
    dlq_arn = client.get_queue_attributes(QueueUrl=dlq_url, AttributeNames=["QueueArn"])[
        "Attributes"
    ]["QueueArn"]
    redrive = {"deadLetterTargetArn": dlq_arn, "maxReceiveCount": str(MAX_RECEIVE_COUNT)}
    attributes = {
        "VisibilityTimeout": str(VISIBILITY_TIMEOUT),
        "RedrivePolicy": json.dumps(redrive),
    }
    return str(client.create_queue(QueueName=QUEUE_NAME, Attributes=attributes)["QueueUrl"])


async def send_job(job_id: object) -> None:
    """Put a job on the queue. The worker looks the job up by id."""
    settings = get_settings()
    await asyncio.to_thread(
        get_sqs_client().send_message,
        QueueUrl=settings.sqs_queue_url,
        MessageBody=json.dumps({"job_id": str(job_id)}),
    )


if __name__ == "__main__":
    print(ensure_queues(get_sqs_client()))
