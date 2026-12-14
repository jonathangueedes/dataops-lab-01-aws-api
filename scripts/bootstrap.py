#!/usr/bin/env python3
"""Create baseline resources in the local AWS Emulator."""

from __future__ import annotations

from aws_helpers import (
    ensure_dynamodb_table,
    ensure_iam_role,
    ensure_lambda_function,
    ensure_queue,
    ensure_queue_policy_for_sns,
    ensure_s3_bucket,
    ensure_sns_subscription,
    ensure_state_machine,
    ensure_topic,
)
from emulator_env import apply_env, load_settings, make_client


def main() -> None:
    settings = load_settings()
    apply_env(settings)

    s3 = make_client("s3", settings)
    sqs = make_client("sqs", settings)
    sns = make_client("sns", settings)
    dynamodb = make_client("dynamodb", settings)
    iam = make_client("iam", settings)
    lam = make_client("lambda", settings)
    sfn = make_client("stepfunctions", settings)

    for bucket in ("lab-raw", "lab-curated"):
        ensure_s3_bucket(s3, bucket)
        print(f"bucket ready: {bucket}")

    queue_url = ensure_queue(sqs, "lab-events")
    queue_arn = sqs.get_queue_attributes(
        QueueUrl=queue_url, AttributeNames=["QueueArn"]
    )["Attributes"]["QueueArn"]
    print("queue ready: lab-events")

    topic_arn = ensure_topic(sns, "lab-alerts")
    ensure_queue_policy_for_sns(sqs, queue_url, queue_arn, topic_arn)
    ensure_sns_subscription(sns, topic_arn, queue_arn)
    print("topic ready: lab-alerts (subscribed to lab-events)")

    ensure_dynamodb_table(dynamodb, "lab-state")
    print("table ready: lab-state")

    lambda_role = ensure_iam_role(iam, "lab-lambda-role", "lambda.amazonaws.com")
    ensure_lambda_function(lam, iam, "lab-echo", "lab-lambda-role", create_role=False)
    print("lambda ready: lab-echo")

    sfn_role = ensure_iam_role(iam, "lab-sfn-role", "states.amazonaws.com")
    ensure_state_machine(sfn, "lab-pipeline", sfn_role)
    print("state machine ready: lab-pipeline")

    assert lambda_role


if __name__ == "__main__":
    main()
