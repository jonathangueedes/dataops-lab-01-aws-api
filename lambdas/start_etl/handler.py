import json
import os
import urllib.parse
import uuid

import boto3
from common import now_iso, table_name_from_key


def handler(event, context):
    sfn = boto3.client("stepfunctions")
    state_machine_arn = os.environ["STATE_MACHINE_ARN"]
    started = []

    for record in event.get("Records", []):
        body = record.get("body", "")
        if isinstance(body, str):
            try:
                payload = json.loads(body)
            except json.JSONDecodeError:
                continue
        else:
            payload = body

        if not isinstance(payload, dict) or payload.get("Event") == "s3:TestEvent":
            continue

        for s3_record in payload.get("Records", []):
            s3_info = s3_record.get("s3", {})
            bucket = s3_info.get("bucket", {}).get("name")
            raw_key = s3_info.get("object", {}).get("key")
            if not bucket or not raw_key:
                continue

            key = urllib.parse.unquote_plus(raw_key)
            run_id = uuid.uuid4().hex
            table_name = table_name_from_key(key)
            execution_input = {
                "bucket": bucket,
                "key": key,
                "table_name": table_name,
                "run_id": run_id,
                "source_event_time": s3_record.get("eventTime") or payload.get("Time"),
                "received_at": now_iso(),
            }
            execution = sfn.start_execution(
                stateMachineArn=state_machine_arn,
                input=json.dumps(execution_input),
            )
            started.append(
                {
                    "table_name": table_name,
                    "run_id": run_id,
                    "bucket": bucket,
                    "key": key,
                    "executionArn": execution["executionArn"],
                }
            )

    return {"started": started}
