"""Idempotent helpers to create baseline resources in the AWS Emulator."""

from __future__ import annotations

import io
import json
import time
import zipfile

from botocore.exceptions import ClientError

ACCOUNT_ID = "000000000000"
DEFAULT_LAMBDA_CODE = 'def handler(event, context):\n    return {"echo": event}\n'
DEFAULT_STATE_MACHINE = {
    "StartAt": "Pass",
    "States": {"Pass": {"Type": "Pass", "End": True}},
}


def ensure_s3_bucket(s3, name: str) -> None:
    try:
        s3.head_bucket(Bucket=name)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in ("404", "NoSuchBucket", "NotFound"):
            s3.create_bucket(Bucket=name)
        else:
            raise


def ensure_queue(sqs, name: str) -> str:
    return sqs.create_queue(QueueName=name)["QueueUrl"]


def ensure_topic(sns, name: str) -> str:
    return sns.create_topic(Name=name)["TopicArn"]


def ensure_queue_policy_for_sns(sqs, queue_url: str, queue_arn: str, topic_arn: str) -> None:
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


def ensure_sns_subscription(sns, topic_arn: str, queue_arn: str) -> str:
    existing = sns.list_subscriptions_by_topic(TopicArn=topic_arn).get("Subscriptions", [])
    for sub in existing:
        if sub.get("Protocol") == "sqs" and sub.get("Endpoint") == queue_arn:
            return sub["SubscriptionArn"]
    return sns.subscribe(
        TopicArn=topic_arn,
        Protocol="sqs",
        Endpoint=queue_arn,
        ReturnSubscriptionArn=True,
    )["SubscriptionArn"]


def ensure_dynamodb_table(ddb, name: str, key: str = "id") -> None:
    try:
        ddb.describe_table(TableName=name)
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
        ddb.create_table(
            TableName=name,
            KeySchema=[{"AttributeName": key, "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": key, "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
    ddb.get_waiter("table_exists").wait(TableName=name)


def ensure_iam_role(iam, name: str, service: str) -> str:
    trust = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": service},
                "Action": "sts:AssumeRole",
            }
        ],
    }
    try:
        return iam.create_role(
            RoleName=name, AssumeRolePolicyDocument=json.dumps(trust)
        )["Role"]["Arn"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "EntityAlreadyExists":
            return iam.get_role(RoleName=name)["Role"]["Arn"]
        raise


def lambda_zip(code: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("index.py", code)
    return buffer.getvalue()


def wait_for_lambda_active(lam, name: str, timeout: int = 60) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        config = lam.get_function_configuration(FunctionName=name)
        state = config.get("State")
        if state in (None, "Active"):
            return config["FunctionArn"]
        if state == "Failed":
            raise RuntimeError(
                f"Lambda {name} entered Failed state: {config.get('StateReason')}"
            )
        time.sleep(1)
    raise TimeoutError(f"Lambda {name} did not become Active")


def ensure_lambda_function(
    lam,
    iam,
    name: str,
    role_name: str,
    code: str = DEFAULT_LAMBDA_CODE,
    runtime: str = "python3.12",
    handler: str = "index.handler",
    create_role: bool = True,
) -> str:
    if create_role:
        role_arn = ensure_iam_role(iam, role_name, "lambda.amazonaws.com")
    else:
        role_arn = iam.get_role(RoleName=role_name)["Role"]["Arn"]

    zip_bytes = lambda_zip(code)
    try:
        lam.get_function(FunctionName=name)
        lam.update_function_code(FunctionName=name, ZipFile=zip_bytes)
        wait_for_lambda_active(lam, name)
        config = lam.get_function_configuration(FunctionName=name)
        if (
            config.get("Runtime") != runtime
            or config.get("Handler") != handler
            or config.get("Role") != role_arn
        ):
            lam.update_function_configuration(
                FunctionName=name,
                Runtime=runtime,
                Handler=handler,
                Role=role_arn,
            )
        wait_for_lambda_active(lam, name)
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
        lam.create_function(
            FunctionName=name,
            Runtime=runtime,
            Role=role_arn,
            Handler=handler,
            Code={"ZipFile": zip_bytes},
            Timeout=10,
        )
        wait_for_lambda_active(lam, name)
    return lam.get_function_configuration(FunctionName=name)["FunctionArn"]


def ensure_state_machine(sfn, name: str, role_arn: str, definition=None) -> str:
    if definition is None:
        definition = DEFAULT_STATE_MACHINE
    definition_str = definition if isinstance(definition, str) else json.dumps(definition)
    for machine in sfn.list_state_machines().get("stateMachines", []):
        if machine.get("name") == name:
            return machine["stateMachineArn"]
    return sfn.create_state_machine(
        name=name, definition=definition_str, roleArn=role_arn
    )["stateMachineArn"]
