from __future__ import annotations

import json
import time
import uuid

from scripts.aws_helpers import (
    ensure_queue,
    ensure_queue_policy_for_sns,
    ensure_sns_subscription,
    ensure_topic,
)


def test_sqs_roundtrip(sqs):
    queue_name = f"lab-test-sqs-{uuid.uuid4().hex[:8]}"
    queue_url = ensure_queue(sqs, queue_name)
    try:
        sqs.send_message(QueueUrl=queue_url, MessageBody="hello-sqs")
        messages = sqs.receive_message(
            QueueUrl=queue_url, MaxNumberOfMessages=1, WaitTimeSeconds=2
        ).get("Messages", [])
        assert messages
        assert messages[0]["Body"] == "hello-sqs"
    finally:
        sqs.delete_queue(QueueUrl=queue_url)


def test_sns_delivers_to_subscribed_sqs(sqs, sns):
    suffix = uuid.uuid4().hex[:8]
    topic_arn = ensure_topic(sns, f"lab-test-topic-{suffix}")
    queue_url = ensure_queue(sqs, f"lab-test-queue-{suffix}")
    queue_arn = sqs.get_queue_attributes(
        QueueUrl=queue_url, AttributeNames=["QueueArn"]
    )["Attributes"]["QueueArn"]
    try:
        ensure_queue_policy_for_sns(sqs, queue_url, queue_arn, topic_arn)
        ensure_sns_subscription(sns, topic_arn, queue_arn)
        sns.publish(TopicArn=topic_arn, Message="hello-sns")

        received = None
        for _ in range(10):
            messages = sqs.receive_message(
                QueueUrl=queue_url, MaxNumberOfMessages=1, WaitTimeSeconds=1
            ).get("Messages", [])
            if messages:
                received = json.loads(messages[0]["Body"])["Message"]
                break
            time.sleep(0.5)

        assert received == "hello-sns"
    finally:
        try:
            subscriptions = sns.list_subscriptions_by_topic(TopicArn=topic_arn).get(
                "Subscriptions", []
            )
            for subscription in subscriptions:
                sns.unsubscribe(SubscriptionArn=subscription["SubscriptionArn"])
        except Exception:
            pass
        sns.delete_topic(TopicArn=topic_arn)
        sqs.delete_queue(QueueUrl=queue_url)
