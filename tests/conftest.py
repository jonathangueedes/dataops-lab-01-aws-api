from __future__ import annotations

import ssl
import sys
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.emulator_env import apply_env, load_settings, make_client  # noqa: E402


@pytest.fixture(scope="session")
def settings():
    value = load_settings()
    apply_env(value)
    return value


@pytest.fixture(scope="session", autouse=True)
def emulator_ready(settings):
    url = settings["endpoint_url"].rstrip("/") + "/__admin/health"
    context = ssl.create_default_context(cafile=settings["verify"])
    try:
        with urllib.request.urlopen(url, context=context, timeout=5) as response:
            assert response.status == 200
    except Exception as exc:  # pragma: no cover - message for the operator
        raise RuntimeError(
            "AWS Emulator is not reachable. Run 'make up' first."
        ) from exc


@pytest.fixture(scope="session")
def sts(settings):
    return make_client("sts", settings)


@pytest.fixture(scope="session")
def s3(settings):
    return make_client("s3", settings)


@pytest.fixture(scope="session")
def sqs(settings):
    return make_client("sqs", settings)


@pytest.fixture(scope="session")
def sns(settings):
    return make_client("sns", settings)


@pytest.fixture(scope="session")
def dynamodb(settings):
    return make_client("dynamodb", settings)


@pytest.fixture(scope="session")
def iam(settings):
    return make_client("iam", settings)


@pytest.fixture(scope="session")
def lambda_client(settings):
    return make_client("lambda", settings)


@pytest.fixture(scope="session")
def sfn(settings):
    return make_client("stepfunctions", settings)
