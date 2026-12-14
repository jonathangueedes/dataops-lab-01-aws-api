from __future__ import annotations

import json
import time
import uuid

from scripts.aws_helpers import (
    ensure_iam_role,
    ensure_lambda_function,
    ensure_state_machine,
)


def test_lambda_invoke(lambda_client, iam):
    suffix = uuid.uuid4().hex[:8]
    function_name = f"lab-test-fn-{suffix}"
    role_name = f"lab-test-lambda-role-{suffix}"
    ensure_lambda_function(lambda_client, iam, function_name, role_name)
    try:
        result = lambda_client.invoke(
            FunctionName=function_name,
            Payload=json.dumps({"hello": "world"}),
        )
        assert result["StatusCode"] == 200
        payload = json.loads(result["Payload"].read())
        assert payload == {"echo": {"hello": "world"}}
    finally:
        try:
            lambda_client.delete_function(FunctionName=function_name)
        except Exception:
            pass
        try:
            iam.delete_role(RoleName=role_name)
        except Exception:
            pass


def test_step_functions_execution(sfn, iam):
    suffix = uuid.uuid4().hex[:8]
    role_name = f"lab-test-sfn-role-{suffix}"
    role_arn = ensure_iam_role(iam, role_name, "states.amazonaws.com")
    state_machine_name = f"lab-test-sm-{suffix}"
    state_machine_arn = ensure_state_machine(sfn, state_machine_name, role_arn)
    try:
        execution = sfn.start_execution(
            stateMachineArn=state_machine_arn, input="{}"
        )
        status = "RUNNING"
        for _ in range(20):
            description = sfn.describe_execution(
                executionArn=execution["executionArn"]
            )
            status = description["status"]
            if status != "RUNNING":
                break
            time.sleep(0.5)
        assert status == "SUCCEEDED"
    finally:
        try:
            sfn.delete_state_machine(stateMachineArn=state_machine_arn)
        except Exception:
            pass
        try:
            iam.delete_role(RoleName=role_name)
        except Exception:
            pass
