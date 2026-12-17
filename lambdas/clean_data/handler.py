import os
from pathlib import Path

import boto3
from common import clean_csv_bytes, now_iso


def handler(event, context):
    bucket = event["bucket"]
    key = event["key"]
    table_name = event["table_name"]

    suffix = Path(key).suffix.lower()
    if suffix != ".csv":
        raise ValueError(
            f"unsupported file type {suffix or '(none)'}; this lab expects .csv"
        )

    s3 = boto3.client("s3")
    body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    result = clean_csv_bytes(body)

    bronze_bucket = os.environ.get("BRONZE_BUCKET", "bronze")
    bronze_key = f"{table_name}/{Path(key).stem}.parquet"
    s3.put_object(
        Bucket=bronze_bucket,
        Key=bronze_key,
        Body=result["data"],
        ContentType="application/vnd.apache.parquet",
    )

    return {
        **event,
        "bronze_bucket": bronze_bucket,
        "bronze_key": bronze_key,
        "rows_in": result["rows_in"],
        "rows_out": result["rows_out"],
        "rows_dropped": result["rows_dropped"],
        "rows_dropped_missing": result["rows_dropped_missing"],
        "rows_dropped_duplicates": result["rows_dropped_duplicates"],
        "columns": result["columns"],
        "engine": result["engine"],
        "cleaned_at": now_iso(),
    }
