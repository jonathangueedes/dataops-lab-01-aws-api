from __future__ import annotations

import uuid

from scripts.aws_helpers import ensure_dynamodb_table


def test_dynamodb_roundtrip(dynamodb):
    table_name = f"lab-test-table-{uuid.uuid4().hex[:8]}"
    ensure_dynamodb_table(dynamodb, table_name)
    try:
        dynamodb.put_item(
            TableName=table_name,
            Item={"id": {"S": "1"}, "value": {"S": "ok"}},
        )
        item = dynamodb.get_item(
            TableName=table_name, Key={"id": {"S": "1"}}
        )["Item"]
        assert item["value"]["S"] == "ok"
    finally:
        dynamodb.delete_table(TableName=table_name)
