from __future__ import annotations

import io
import json
import time
import uuid

import pyarrow as pa
import pyarrow.parquet as pq
from botocore.exceptions import ClientError

LANDING_BUCKET = "landing"
BRONZE_BUCKET = "bronze"
CATALOG_TABLE = "etl-catalog"
NOTIFICATION_QUEUE = "etl-notifications-sink"


def _decode_item(item: dict) -> dict:
    result = {}
    for key, value in item.items():
        if "S" in value:
            result[key] = value["S"]
        elif "N" in value:
            number = value["N"]
            result[key] = int(number) if number.lstrip("-").isdigit() else float(number)
        elif "BOOL" in value:
            result[key] = value["BOOL"]
    return result


def _get_catalog_item(dynamodb, table_name: str):
    response = dynamodb.get_item(
        TableName=CATALOG_TABLE, Key={"table_name": {"S": table_name}}
    )
    item = response.get("Item")
    return _decode_item(item) if item else None


def _wait_for_catalog(dynamodb, table_name: str, expected_status: str, timeout: int = 120):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = _get_catalog_item(dynamodb, table_name)
        if last and last.get("status") == expected_status:
            return last
        time.sleep(1)
    raise AssertionError(
        f"catalog item {table_name} did not reach {expected_status}; last={last}"
    )


def _drain_queue(sqs, queue_url: str) -> None:
    while True:
        messages = sqs.receive_message(
            QueueUrl=queue_url, MaxNumberOfMessages=10, WaitTimeSeconds=0
        ).get("Messages", [])
        if not messages:
            return
        for message in messages:
            sqs.delete_message(
                QueueUrl=queue_url, ReceiptHandle=message["ReceiptHandle"]
            )


def _wait_for_notification(sqs, queue_url: str, table_name: str, status: str, timeout: int = 60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        messages = sqs.receive_message(
            QueueUrl=queue_url, MaxNumberOfMessages=10, WaitTimeSeconds=1
        ).get("Messages", [])
        for message in messages:
            envelope = json.loads(message["Body"])
            payload = envelope
            if isinstance(envelope, dict) and "Message" in envelope:
                try:
                    payload = json.loads(envelope["Message"])
                except (TypeError, json.JSONDecodeError):
                    payload = envelope
            if (
                isinstance(payload, dict)
                and payload.get("table_name") == table_name
                and payload.get("status") == status
            ):
                return payload
    raise AssertionError(
        f"notification {status} for {table_name} not received from {queue_url}"
    )


def test_etl_resources_ready(s3, sqs, sns, dynamodb, lambda_client, sfn):
    buckets = {bucket["Name"] for bucket in s3.list_buckets()["Buckets"]}
    assert {LANDING_BUCKET, BRONZE_BUCKET}.issubset(buckets)

    for queue_name in ("landing-events", NOTIFICATION_QUEUE):
        assert sqs.get_queue_url(QueueName=queue_name)["QueueUrl"].endswith(queue_name)

    tables = set(dynamodb.list_tables()["TableNames"])
    assert CATALOG_TABLE in tables

    topics = {topic["TopicArn"] for topic in sns.list_topics()["Topics"]}
    assert any(arn.endswith(":etl-notifications") for arn in topics)

    functions = {
        function["FunctionName"]
        for function in lambda_client.list_functions()["Functions"]
    }
    assert {
        "etl-start",
        "etl-pre-update-catalog",
        "etl-clean-data",
        "etl-update-catalog",
        "etl-notify",
    }.issubset(functions)

    machines = {
        machine["name"]
        for machine in sfn.list_state_machines()["stateMachines"]
    }
    assert "etl-pipeline" in machines

    notification = s3.get_bucket_notification_configuration(Bucket=LANDING_BUCKET)
    assert notification.get("QueueConfigurations")


def test_etl_success_flow(s3, sqs, dynamodb):
    suffix = uuid.uuid4().hex[:8]
    table_name = f"orders_{suffix}"
    key = f"{table_name}.csv"
    bronze_key = f"{table_name}/{table_name}.parquet"
    csv_body = (
        "id,name,amount\n"
        "1, Ana ,10.5\n"
        "2,,20.0\n"
        "3,Bruno,30.0\n"
        "1,Ana,10.5\n"
        "4,Carla,null\n"
        "5,Diego,50.0\n"
    ).encode()

    notification_url = sqs.get_queue_url(QueueName=NOTIFICATION_QUEUE)["QueueUrl"]
    _drain_queue(sqs, notification_url)

    try:
        s3.put_object(Bucket=LANDING_BUCKET, Key=key, Body=csv_body)

        catalog = _wait_for_catalog(dynamodb, table_name, "SUCCESS")
        assert catalog["rows_in"] == 6
        assert catalog["rows_out"] == 3
        assert catalog["rows_dropped"] == 3
        assert catalog["bronze_bucket"] == BRONZE_BUCKET
        assert catalog["bronze_key"] == bronze_key
        assert catalog["source_bucket"] == LANDING_BUCKET
        assert catalog["source_key"] == key
        assert catalog["engine"] in {
            "duckdb-parquet",
            "pandas-parquet",
            "stdlib-parquet",
        }
        assert catalog["run_id"]
        assert catalog["started_at"]
        assert catalog["finished_at"]

        bronze = s3.get_object(Bucket=BRONZE_BUCKET, Key=bronze_key)["Body"].read()
        assert bronze[:4] == b"PAR1"
        assert bronze[-4:] == b"PAR1"
        table = pq.read_table(io.BytesIO(bronze))
        assert table.column_names == ["id", "name", "amount"]
        assert all(field.type == pa.string() for field in table.schema)
        rows = table.to_pylist()
        assert len(rows) == 3
        assert {row["name"] for row in rows} == {"Ana", "Bruno", "Diego"}
        assert {row["id"] for row in rows} == {"1", "3", "5"}
        assert {row["amount"] for row in rows} == {"10.5", "30.0", "50.0"}
        assert all(row["name"] and row["amount"] for row in rows)

        notification = _wait_for_notification(
            sqs, notification_url, table_name, "SUCCESS"
        )
        assert notification["rows_out"] == 3
        assert notification["bronze_key"] == bronze_key
    finally:
        for bucket, object_key in ((LANDING_BUCKET, key), (BRONZE_BUCKET, bronze_key)):
            try:
                s3.delete_object(Bucket=bucket, Key=object_key)
            except ClientError:
                pass
        dynamodb.delete_item(
            TableName=CATALOG_TABLE, Key={"table_name": {"S": table_name}}
        )


def test_etl_failure_flow(s3, sqs, dynamodb):
    suffix = uuid.uuid4().hex[:8]
    table_name = f"bad_{suffix}"
    key = f"{table_name}.txt"

    notification_url = sqs.get_queue_url(QueueName=NOTIFICATION_QUEUE)["QueueUrl"]
    _drain_queue(sqs, notification_url)

    try:
        s3.put_object(Bucket=LANDING_BUCKET, Key=key, Body=b"not a csv file")

        catalog = _wait_for_catalog(dynamodb, table_name, "FAILED")
        assert catalog["error"] == "ValueError"
        assert "unsupported file type" in catalog["cause"]

        notification = _wait_for_notification(
            sqs, notification_url, table_name, "FAILED"
        )
        assert notification["error"] == "ValueError"
        assert "unsupported file type" in notification["cause"]

        objects = s3.list_objects_v2(
            Bucket=BRONZE_BUCKET, Prefix=f"{table_name}/"
        ).get("Contents", [])
        assert objects == []
    finally:
        try:
            s3.delete_object(Bucket=LANDING_BUCKET, Key=key)
        except ClientError:
            pass
        dynamodb.delete_item(
            TableName=CATALOG_TABLE, Key={"table_name": {"S": table_name}}
        )
