import json
import os

import boto3
from common import now_iso


def handler(event, context):
    topic_arn = os.environ["SNS_TOPIC_ARN"]
    status = event.get("status", "UNKNOWN")
    table_name = event.get("table_name", "unknown")

    payload = {**event, "notified_at": now_iso()}
    subject = f"[DataOps] ETL {status}: {table_name}"[:100]
    response = boto3.client("sns").publish(
        TopicArn=topic_arn,
        Subject=subject,
        Message=json.dumps(payload, default=str),
    )

    return {
        "status": status,
        "table_name": table_name,
        "subject": subject,
        "message_id": response.get("MessageId"),
    }
