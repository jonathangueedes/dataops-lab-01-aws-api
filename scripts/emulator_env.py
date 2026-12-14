"""Shared helpers to connect to the local AWS Emulator."""

from __future__ import annotations

import configparser
import os
from pathlib import Path
from typing import Any

import boto3

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PORT = "9297"
ACCOUNT_ID = "000000000000"


def runtime_dir() -> Path:
    return Path(os.environ.get("EMULATOR_RUNTIME_DIR", REPO_ROOT / ".runtime" / "aws-emulator"))


def load_settings() -> dict[str, Any]:
    port = os.environ.get("AWS_EMULATOR_PORT", DEFAULT_PORT)
    base = runtime_dir() / port
    endpoint = os.environ.get("AWS_ENDPOINT_URL", f"https://127.0.0.1:{port}")
    ca_bundle = os.environ.get("AWS_CA_BUNDLE", str(base / "ca.pem"))
    credentials_file = os.environ.get(
        "AWS_SHARED_CREDENTIALS_FILE", str(base / "emulator_credentials")
    )
    parser = configparser.ConfigParser()
    if not parser.read(credentials_file):
        raise FileNotFoundError(
            f"Emulator credentials not found at {credentials_file}. Run 'make up' first."
        )
    section = parser.sections()[0] if parser.sections() else "default"
    credentials = {
        "aws_access_key_id": parser.get(section, "aws_access_key_id"),
        "aws_secret_access_key": parser.get(section, "aws_secret_access_key"),
    }
    region = os.environ.get("AWS_REGION", "us-east-1")
    return {
        "port": port,
        "endpoint_url": endpoint,
        "verify": ca_bundle,
        "region_name": region,
        "credentials": credentials,
    }


def apply_env(settings: dict[str, Any]) -> None:
    os.environ["AWS_ENDPOINT_URL"] = settings["endpoint_url"]
    os.environ["AWS_CA_BUNDLE"] = settings["verify"]
    os.environ["AWS_REGION"] = settings["region_name"]
    os.environ["AWS_DEFAULT_REGION"] = settings["region_name"]
    os.environ["AWS_DISABLE_HOST_PREFIX_INJECTION"] = "true"
    os.environ["AWS_EC2_METADATA_DISABLED"] = "true"
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE"):
        os.environ.pop(key, None)


def make_client(service: str, settings: dict[str, Any], **kwargs: Any) -> Any:
    params: dict[str, Any] = {
        "endpoint_url": settings["endpoint_url"],
        "region_name": settings["region_name"],
        "verify": settings["verify"],
    }
    params.update(settings["credentials"])
    params.update(kwargs)
    return boto3.client(service, **params)
