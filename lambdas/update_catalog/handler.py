import os

import boto3
from common import from_dynamodb_item, now_iso, to_dynamodb_item


def handler(event, context):
    table_name = event["table_name"]
    status = event["status"]
    dynamodb = boto3.client("dynamodb")
    catalog_table = os.environ["CATALOG_TABLE"]

    response = dynamodb.get_item(
        TableName=catalog_table,
        Key={"table_name": {"S": table_name}},
    )
    existing = (
        from_dynamodb_item(response["Item"]) if response.get("Item") else {}
    )

    now = now_iso()
    item = {
        **existing,
        "table_name": table_name,
        "status": status,
        "run_id": event.get("run_id", existing.get("run_id", "")),
        "updated_at": now,
        "finished_at": now,
    }

    if status == "SUCCESS":
        for field in ("bronze_bucket", "bronze_key", "engine"):
            if field in event:
                item[field] = event[field]
        for field in ("rows_in", "rows_out", "rows_dropped"):
            if field in event:
                item[field] = int(event[field])
        if "columns" in event:
            item["columns"] = event["columns"]
        item["message"] = "ETL completed successfully"
        item.pop("error", None)
        item.pop("cause", None)
    else:
        item["error"] = str(event.get("error", "ETLFailed"))
        item["cause"] = str(event.get("cause", ""))
        item["message"] = "ETL failed"

    dynamodb.put_item(TableName=catalog_table, Item=to_dynamodb_item(item))

    return {
        "table_name": table_name,
        "run_id": item.get("run_id"),
        "status": status,
        "updated_at": now,
        "message": item["message"],
        "bronze_bucket": item.get("bronze_bucket"),
        "bronze_key": item.get("bronze_key"),
        "rows_in": item.get("rows_in"),
        "rows_out": item.get("rows_out"),
        "rows_dropped": item.get("rows_dropped"),
        "engine": item.get("engine"),
        "error": item.get("error"),
        "cause": item.get("cause"),
    }
