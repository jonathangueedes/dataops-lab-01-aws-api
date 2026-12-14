from __future__ import annotations

import uuid

from botocore.exceptions import ClientError


def test_s3_roundtrip(s3):
    bucket = f"lab-test-s3-{uuid.uuid4().hex[:8]}"
    key = "hello.txt"
    try:
        s3.create_bucket(Bucket=bucket)
        s3.put_object(Bucket=bucket, Key=key, Body=b"hello emulator")
        body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        assert body == b"hello emulator"
        keys = [
            obj["Key"]
            for obj in s3.list_objects_v2(Bucket=bucket).get("Contents", [])
        ]
        assert key in keys
    finally:
        try:
            s3.delete_object(Bucket=bucket, Key=key)
            s3.delete_bucket(Bucket=bucket)
        except ClientError:
            pass
