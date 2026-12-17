import os

import boto3
from common import now_iso, to_dynamodb_item


def handler(event, context):
    table_name = event["table_name"]
    bucket = event["bucket"]
    key = event["key"]
    run_id = event["run_id"]

    s3 = boto3.client("s3")
    dynamodb = boto3.client("dynamodb")
    head = s3.head_object(Bucket=bucket, Key=key)

    now = now_iso()
    item = {
        "table_name": table_name,
        "status": "IN_PROGRESS",
        "run_id": run_id,
        "source_bucket": bucket,
        "source_key": key,
        "source_size": int(head.get("ContentLength", 0)),
        "source_etag": str(head.get("ETag", "")).strip('"'),
        "started_at": now,
        "updated_at": now,
        "message": "Catalog pre-update completed; ETL in progress",
    }
    dynamodb.put_item(
        TableName=os.environ["CATALOG_TABLE"],
        Item=to_dynamodb_item(item),
    )

    return {
        **event,
        "source_size": item["source_size"],
        "source_etag": item["source_etag"],
        "started_at": now,
        "message": item["message"],
    }
