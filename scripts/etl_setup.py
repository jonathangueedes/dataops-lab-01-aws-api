"""Provision the event-driven ETL pipeline in the AWS Emulator."""

from __future__ import annotations

import json
import os
import time
import zipfile
from io import BytesIO
from pathlib import Path

from botocore.exceptions import ClientError

from aws_helpers import (
    ensure_dynamodb_table,
    ensure_iam_role,
    ensure_queue,
    ensure_s3_bucket,
    ensure_topic,
    wait_for_lambda_active,
)
from emulator_env import apply_env, load_settings, make_client

REPO_ROOT = Path(__file__).resolve().parent.parent
LAMBDAS_DIR = REPO_ROOT / "lambdas"
REGION = "us-east-1"
ACCOUNT = "000000000000"

LANDING_BUCKET = "landing"
BRONZE_BUCKET = "bronze"
EVENT_QUEUE = "landing-events"
NOTIFICATION_TOPIC = "etl-notifications"
NOTIFICATION_SINK_QUEUE = "etl-notifications-sink"
CATALOG_TABLE = "etl-catalog"
STATE_MACHINE_NAME = "etl-pipeline"
LAMBDA_ROLE = "etl-lambda-role"
SFN_ROLE = "etl-sfn-role"
DEFAULT_NOTIFICATION_EMAIL = "dataops-lab@example.com"


def _build_lambda_zip(handler_dir: str) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(LAMBDAS_DIR / "common.py", "common.py")
        archive.write(LAMBDAS_DIR / "parquet_writer.py", "parquet_writer.py")
        archive.write(LAMBDAS_DIR / handler_dir / "handler.py", "handler.py")
    return buffer.getvalue()


def _needs_config_update(current: dict, desired: dict) -> bool:
    current_env = (current.get("Environment") or {}).get("Variables") or {}
    desired_env = (desired.get("Environment") or {}).get("Variables") or {}
    return (
        current.get("Runtime") != desired["Runtime"]
        or current.get("Role") != desired["Role"]
        or current.get("Handler") != desired["Handler"]
        or current.get("Timeout") != desired["Timeout"]
        or current_env != desired_env
    )


def _update_lambda_code(lam, name: str, zip_bytes: bytes, timeout: int = 30) -> None:
    deadline = time.time() + timeout
    while True:
        try:
            lam.update_function_code(FunctionName=name, ZipFile=zip_bytes)
            return
        except ClientError as exc:
            if (
                exc.response["Error"]["Code"] != "ResourceConflictException"
                or time.time() >= deadline
            ):
                raise
            time.sleep(0.5)


def _update_lambda_config(lam, name: str, config: dict, timeout: int = 30) -> None:
    deadline = time.time() + timeout
    while True:
        try:
            lam.update_function_configuration(FunctionName=name, **config)
            return
        except ClientError as exc:
            if (
                exc.response["Error"]["Code"] != "ResourceConflictException"
                or time.time() >= deadline
            ):
                raise
            time.sleep(0.5)


def _ensure_lambda(lam, name: str, handler_dir: str, role_arn: str, env: dict, timeout: int = 30) -> str:
    zip_bytes = _build_lambda_zip(handler_dir)
    config = {
        "Runtime": "python3.12",
        "Role": role_arn,
        "Handler": "handler.handler",
        "Timeout": timeout,
        "Environment": {"Variables": env},
    }
    try:
        lam.get_function(FunctionName=name)
        wait_for_lambda_active(lam, name)
        _update_lambda_code(lam, name, zip_bytes)
        wait_for_lambda_active(lam, name)
        current = lam.get_function_configuration(FunctionName=name)
        if _needs_config_update(current, config):
            _update_lambda_config(lam, name, config)
        wait_for_lambda_active(lam, name)
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
        lam.create_function(
            FunctionName=name,
            Code={"ZipFile": zip_bytes},
            **config,
        )
        wait_for_lambda_active(lam, name)
    return lam.get_function_configuration(FunctionName=name)["FunctionArn"]


def _ensure_subscription(sns, topic_arn: str, protocol: str, endpoint: str) -> str:
    for subscription in sns.list_subscriptions_by_topic(TopicArn=topic_arn).get("Subscriptions", []):
        if subscription.get("Protocol") == protocol and subscription.get("Endpoint") == endpoint:
            return subscription.get("SubscriptionArn", "")
    return sns.subscribe(
        TopicArn=topic_arn,
        Protocol=protocol,
        Endpoint=endpoint,
        ReturnSubscriptionArn=True,
    ).get("SubscriptionArn", "")


def _allow_s3_to_queue(sqs, queue_url: str, queue_arn: str, bucket_arn: str) -> None:
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "s3.amazonaws.com"},
                "Action": "sqs:SendMessage",
                "Resource": queue_arn,
                "Condition": {"ArnEquals": {"aws:SourceArn": bucket_arn}},
            }
        ],
    }
    sqs.set_queue_attributes(QueueUrl=queue_url, Attributes={"Policy": json.dumps(policy)})


def _allow_sns_to_queue(sqs, queue_url: str, queue_arn: str, topic_arn: str) -> None:
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "sns.amazonaws.com"},
                "Action": "sqs:SendMessage",
                "Resource": queue_arn,
                "Condition": {"ArnEquals": {"aws:SourceArn": topic_arn}},
            }
        ],
    }
    sqs.set_queue_attributes(QueueUrl=queue_url, Attributes={"Policy": json.dumps(policy)})


def _put_sfn_policy(iam, function_arns: list[str]) -> None:
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": ["lambda:InvokeFunction"],
                "Resource": function_arns,
            }
        ],
    }
    iam.put_role_policy(
        RoleName=SFN_ROLE,
        PolicyName="etl-sfn-invoke-lambdas",
        PolicyDocument=json.dumps(policy),
    )


def _put_lambda_policy(
    iam,
    queue_arn: str,
    topic_arn: str,
    state_machine_arn: str,
    function_arns: list[str],
) -> None:
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": ["s3:GetObject"],
                "Resource": [f"arn:aws:s3:::{LANDING_BUCKET}/*"],
            },
            {
                "Effect": "Allow",
                "Action": ["s3:PutObject"],
                "Resource": [f"arn:aws:s3:::{BRONZE_BUCKET}/*"],
            },
            {
                "Effect": "Allow",
                "Action": ["s3:ListBucket"],
                "Resource": [
                    f"arn:aws:s3:::{LANDING_BUCKET}",
                    f"arn:aws:s3:::{BRONZE_BUCKET}",
                ],
            },
            {
                "Effect": "Allow",
                "Action": [
                    "dynamodb:PutItem",
                    "dynamodb:GetItem",
                    "dynamodb:UpdateItem",
                    "dynamodb:DescribeTable",
                ],
                "Resource": [
                    f"arn:aws:dynamodb:{REGION}:{ACCOUNT}:table/{CATALOG_TABLE}"
                ],
            },
            {
                "Effect": "Allow",
                "Action": [
                    "sqs:ReceiveMessage",
                    "sqs:DeleteMessage",
                    "sqs:GetQueueAttributes",
                    "sqs:ChangeMessageVisibility",
                ],
                "Resource": [queue_arn],
            },
            {
                "Effect": "Allow",
                "Action": ["sns:Publish"],
                "Resource": [topic_arn],
            },
            {
                "Effect": "Allow",
                "Action": ["states:StartExecution"],
                "Resource": [state_machine_arn],
            },
            {
                "Effect": "Allow",
                "Action": ["lambda:InvokeFunction"],
                "Resource": function_arns,
            },
        ],
    }
    iam.put_role_policy(
        RoleName=LAMBDA_ROLE,
        PolicyName="etl-lambda-policy",
        PolicyDocument=json.dumps(policy),
    )


def _build_definition(function_arns: dict[str, str]) -> dict:
    pre = function_arns["pre_update"]
    clean = function_arns["clean"]
    update = function_arns["update"]
    notify = function_arns["notify"]

    return {
        "StartAt": "PreUpdateCatalog",
        "States": {
            "PreUpdateCatalog": {
                "Type": "Task",
                "Resource": "arn:aws:states:::lambda:invoke",
                "Parameters": {"FunctionName": pre, "Payload.$": "$"},
                "OutputPath": "$.Payload",
                "Catch": [
                    {
                        "ErrorEquals": ["States.ALL"],
                        "ResultPath": "$.error",
                        "Next": "UpdateCatalogFailure",
                    }
                ],
                "Next": "CleanData",
            },
            "CleanData": {
                "Type": "Task",
                "Resource": "arn:aws:states:::lambda:invoke",
                "Parameters": {"FunctionName": clean, "Payload.$": "$"},
                "OutputPath": "$.Payload",
                "Catch": [
                    {
                        "ErrorEquals": ["States.ALL"],
                        "ResultPath": "$.error",
                        "Next": "UpdateCatalogFailure",
                    }
                ],
                "Next": "UpdateCatalogSuccess",
            },
            "UpdateCatalogSuccess": {
                "Type": "Task",
                "Resource": "arn:aws:states:::lambda:invoke",
                "Parameters": {
                    "FunctionName": update,
                    "Payload": {
                        "table_name.$": "$.table_name",
                        "run_id.$": "$.run_id",
                        "status": "SUCCESS",
                        "bronze_bucket.$": "$.bronze_bucket",
                        "bronze_key.$": "$.bronze_key",
                        "rows_in.$": "$.rows_in",
                        "rows_out.$": "$.rows_out",
                        "rows_dropped.$": "$.rows_dropped",
                        "columns.$": "$.columns",
                        "engine.$": "$.engine",
                    },
                },
                "OutputPath": "$.Payload",
                "Next": "NotifySuccess",
            },
            "NotifySuccess": {
                "Type": "Task",
                "Resource": "arn:aws:states:::lambda:invoke",
                "Parameters": {
                    "FunctionName": notify,
                    "Payload": {
                        "status": "SUCCESS",
                        "table_name.$": "$.table_name",
                        "run_id.$": "$.run_id",
                        "bronze_bucket.$": "$.bronze_bucket",
                        "bronze_key.$": "$.bronze_key",
                        "rows_in.$": "$.rows_in",
                        "rows_out.$": "$.rows_out",
                        "rows_dropped.$": "$.rows_dropped",
                        "engine.$": "$.engine",
                    },
                },
                "OutputPath": "$.Payload",
                "End": True,
            },
            "UpdateCatalogFailure": {
                "Type": "Task",
                "Resource": "arn:aws:states:::lambda:invoke",
                "Parameters": {
                    "FunctionName": update,
                    "Payload": {
                        "table_name.$": "$.table_name",
                        "run_id.$": "$.run_id",
                        "status": "FAILED",
                        "error.$": "$.error.Error",
                        "cause.$": "$.error.Cause",
                    },
                },
                "OutputPath": "$.Payload",
                "Next": "NotifyFailure",
            },
            "NotifyFailure": {
                "Type": "Task",
                "Resource": "arn:aws:states:::lambda:invoke",
                "Parameters": {
                    "FunctionName": notify,
                    "Payload": {
                        "status": "FAILED",
                        "table_name.$": "$.table_name",
                        "run_id.$": "$.run_id",
                        "error.$": "$.error",
                        "cause.$": "$.cause",
                    },
                },
                "OutputPath": "$.Payload",
                "Next": "ETLFailed",
            },
            "ETLFailed": {
                "Type": "Fail",
                "Error": "ETLFailed",
                "Cause": "ETL processing failed",
            },
        },
    }


def _ensure_state_machine(sfn, definition: dict, role_arn: str) -> str:
    definition_json = json.dumps(definition)
    for machine in sfn.list_state_machines().get("stateMachines", []):
        if machine.get("name") == STATE_MACHINE_NAME:
            sfn.update_state_machine(
                stateMachineArn=machine["stateMachineArn"],
                definition=definition_json,
                roleArn=role_arn,
            )
            return machine["stateMachineArn"]
    return sfn.create_state_machine(
        name=STATE_MACHINE_NAME,
        definition=definition_json,
        roleArn=role_arn,
    )["stateMachineArn"]


def _ensure_esm(lam, queue_arn: str, function_name: str) -> str:
    mappings = lam.list_event_source_mappings(
        EventSourceArn=queue_arn, FunctionName=function_name
    ).get("EventSourceMappings", [])
    if mappings:
        mapping = mappings[0]
        if mapping.get("State") != "Enabled":
            lam.update_event_source_mapping(UUID=mapping["UUID"], Enabled=True)
        return mapping["UUID"]
    response = lam.create_event_source_mapping(
        EventSourceArn=queue_arn,
        FunctionName=function_name,
        BatchSize=1,
        Enabled=True,
    )
    return response["UUID"]


def setup() -> None:
    settings = load_settings()
    apply_env(settings)

    s3 = make_client("s3", settings)
    sqs = make_client("sqs", settings)
    sns = make_client("sns", settings)
    dynamodb = make_client("dynamodb", settings)
    iam = make_client("iam", settings)
    lam = make_client("lambda", settings)
    sfn = make_client("stepfunctions", settings)

    for bucket in (LANDING_BUCKET, BRONZE_BUCKET):
        ensure_s3_bucket(s3, bucket)
        print(f"etl bucket ready: {bucket}")

    queue_url = ensure_queue(sqs, EVENT_QUEUE)
    queue_arn = sqs.get_queue_attributes(
        QueueUrl=queue_url, AttributeNames=["QueueArn"]
    )["Attributes"]["QueueArn"]
    print(f"etl queue ready: {EVENT_QUEUE}")

    topic_arn = ensure_topic(sns, NOTIFICATION_TOPIC)
    sink_url = ensure_queue(sqs, NOTIFICATION_SINK_QUEUE)
    sink_arn = sqs.get_queue_attributes(
        QueueUrl=sink_url, AttributeNames=["QueueArn"]
    )["Attributes"]["QueueArn"]
    _allow_sns_to_queue(sqs, sink_url, sink_arn, topic_arn)
    _ensure_subscription(sns, topic_arn, "sqs", sink_arn)
    email = os.environ.get("NOTIFICATION_EMAIL", DEFAULT_NOTIFICATION_EMAIL)
    email_sub = _ensure_subscription(sns, topic_arn, "email", email)
    print(f"etl notifications ready: {NOTIFICATION_TOPIC} (sink + email {email})")

    ensure_dynamodb_table(dynamodb, CATALOG_TABLE, key="table_name")
    print(f"etl catalog table ready: {CATALOG_TABLE}")

    lambda_role = ensure_iam_role(iam, LAMBDA_ROLE, "lambda.amazonaws.com")
    sfn_role = ensure_iam_role(iam, SFN_ROLE, "states.amazonaws.com")

    catalog_env = {"CATALOG_TABLE": CATALOG_TABLE}
    fn_pre = _ensure_lambda(
        lam, "etl-pre-update-catalog", "pre_update_catalog", lambda_role, catalog_env
    )
    fn_clean = _ensure_lambda(
        lam, "etl-clean-data", "clean_data", lambda_role, {"BRONZE_BUCKET": BRONZE_BUCKET}
    )
    fn_update = _ensure_lambda(
        lam, "etl-update-catalog", "update_catalog", lambda_role, catalog_env
    )
    fn_notify = _ensure_lambda(
        lam, "etl-notify", "notify", lambda_role, {"SNS_TOPIC_ARN": topic_arn}
    )

    _put_sfn_policy(iam, [fn_pre, fn_clean, fn_update, fn_notify])
    definition = _build_definition(
        {"pre_update": fn_pre, "clean": fn_clean, "update": fn_update, "notify": fn_notify}
    )
    state_machine_arn = _ensure_state_machine(sfn, definition, sfn_role)

    fn_start = _ensure_lambda(
        lam,
        "etl-start",
        "start_etl",
        lambda_role,
        {"STATE_MACHINE_ARN": state_machine_arn},
    )

    _put_lambda_policy(
        iam,
        queue_arn,
        topic_arn,
        state_machine_arn,
        [fn_pre, fn_clean, fn_update, fn_notify, fn_start],
    )

    esm_id = _ensure_esm(lam, queue_arn, "etl-start")
    _allow_s3_to_queue(sqs, queue_url, queue_arn, f"arn:aws:s3:::{LANDING_BUCKET}")
    s3.put_bucket_notification_configuration(
        Bucket=LANDING_BUCKET,
        NotificationConfiguration={
            "QueueConfigurations": [
                {
                    "Id": "landing-to-sqs",
                    "QueueArn": queue_arn,
                    "Events": ["s3:ObjectCreated:*"],
                }
            ]
        },
    )

    print(f"etl state machine ready: {STATE_MACHINE_NAME}")
    print(f"etl event source mapping ready: {esm_id}")
    print(f"etl S3 notification ready: s3://{LANDING_BUCKET} -> {EVENT_QUEUE}")
    assert email_sub


if __name__ == "__main__":
    setup()
