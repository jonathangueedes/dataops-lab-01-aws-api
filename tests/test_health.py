from __future__ import annotations

import ssl
import urllib.request


def test_health_endpoint(settings):
    url = settings["endpoint_url"].rstrip("/") + "/__admin/health"
    context = ssl.create_default_context(cafile=settings["verify"])
    with urllib.request.urlopen(url, context=context, timeout=5) as response:
        assert response.status == 200
        assert response.read().decode().strip() == "ok"


def test_sts_identity(sts):
    identity = sts.get_caller_identity()
    assert identity["Account"] == "000000000000"
    assert identity["Arn"] == "arn:aws:iam::000000000000:user/emulator"


def test_baseline_resources(s3, sqs, sns, dynamodb, lambda_client, sfn):
    buckets = {bucket["Name"] for bucket in s3.list_buckets()["Buckets"]}
    assert {"lab-raw", "lab-curated"}.issubset(buckets)

    queue_url = sqs.get_queue_url(QueueName="lab-events")["QueueUrl"]
    assert queue_url.endswith("/lab-events")

    topics = {topic["TopicArn"] for topic in sns.list_topics()["Topics"]}
    assert any(arn.endswith(":lab-alerts") for arn in topics)

    tables = set(dynamodb.list_tables()["TableNames"])
    assert "lab-state" in tables

    functions = {
        function["FunctionName"]
        for function in lambda_client.list_functions()["Functions"]
    }
    assert "lab-echo" in functions

    machines = {
        machine["name"]
        for machine in sfn.list_state_machines()["stateMachines"]
    }
    assert "lab-pipeline" in machines
