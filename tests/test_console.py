from __future__ import annotations

import json
import os
import urllib.request

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _get_json(url: str) -> dict:
    with OPENER.open(url, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def test_stackport_console_connected_to_emulator():
    port = os.environ.get("STACKPORT_UI_PORT", "8088")
    base = f"http://127.0.0.1:{port}"

    health = _get_json(f"{base}/api/health")
    assert health["status"] == "ok"
    assert health["version"] == "0.4.16"
    assert health["endpoint_url"] == "https://127.0.0.1:9297"
    assert health["connection_type"] == "local"
    assert health["connection"]["credentials_source"] == "aws-emulator"
    assert health["connection"]["tls_trust_source"] == "aws-emulator"

    buckets = {bucket["name"] for bucket in _get_json(f"{base}/api/s3/buckets")["buckets"]}
    assert {"landing", "bronze", "lab-raw", "lab-curated"}.issubset(buckets)

    tables = {table["name"] for table in _get_json(f"{base}/api/dynamodb/tables")["tables"]}
    assert {"etl-catalog", "lab-state"}.issubset(tables)

    functions = {
        function["FunctionName"]
        for function in _get_json(f"{base}/api/lambda/functions")["functions"]
    }
    assert {"lab-echo", "etl-start", "etl-clean-data"}.issubset(functions)

    machines = {
        machine["name"]
        for machine in _get_json(f"{base}/api/stepfunctions/state-machines")[
            "stateMachines"
        ]
    }
    assert {"etl-pipeline", "lab-pipeline"}.issubset(machines)
