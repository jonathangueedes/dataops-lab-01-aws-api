# AGENTS.md

This repository is the implementation of **DataOps Lab 01 — AWS API local**.

Before changing anything, read the umbrella context:

1. <https://github.com/jonathangueedes/dataops/blob/main/AGENTS.md>
2. <https://github.com/jonathangueedes/dataops/blob/main/docs/handoff.md>
3. <https://github.com/jonathangueedes/dataops/blob/main/docs/aws-emulator.md>
4. <https://github.com/jonathangueedes/dataops/blob/main/docs/architecture.md>
5. `SPEC.md` (implementation specification for this lab)

## Local scope

Run the official AWS Emulator locally and provide a reproducible AWS API control plane for the other labs.

In scope: S3, SQS, SNS, DynamoDB, Lambda, Step Functions, an event-driven ETL reference
flow (S3 landing → SQS → Lambda → Step Functions → S3 bronze Parquet + DynamoDB
catalog + SNS), the StackPort web console (community project pinned by tag+digest),
generated CA/credentials, smoke tests, Docker Compose, minikube.

## Current state

Implemented. The Compose path is tested with `make up`, `make test` (13 tests), and
`make down`. The event-driven ETL pipeline is provisioned by `scripts/bootstrap_etl.py`
and covered by `tests/test_etl_flow.py`. StackPort `v0.4.16` is included in Compose and
as a minikube sidecar, published at `http://127.0.0.1:8088` and covered by
`tests/test_console.py`. The minikube manifests are present and tested with
`make up-minikube` / `make test` / `make down-minikube`; the host test path uses
`kubectl port-forward` for ports 9297 and 8088 because the generated certificate SAN
does not include the Service DNS name.

## Rules

- No real AWS resources or credentials.
- Pin the AWS Emulator release, RPM checksum, base image digest, community console
  image tag+digest, and Python deps.
- Disable telemetry.
- Keep the control plane and data plane separate: this lab is control plane only.
- Do not test IAM or policy security against the emulator.
- Update the README Mermaid diagram if the implementation changes the architecture.
- Update the umbrella handoff when the lab state changes.

## Commands

```bash
make up
make test
make down
make lint
make up-minikube
make down-minikube
```

## Known constraints

- SNS to SQS delivery requires a queue policy allowing `sns.amazonaws.com`; S3 event
  notifications to SQS require a queue policy allowing `s3.amazonaws.com` with the source
  bucket ARN condition.
- Lambda requires an IAM role with a trust policy and waits for state `Active`. The
  emulator enforces identity-based policies for Lambda execution roles, so the ETL role
  needs explicit S3/SQS/SNS/DynamoDB/Step Functions/Lambda permissions.
- DynamoDB creates tables asynchronously; use the `table_exists` waiter.
- The embedded Lambda runtime is CPython 3.12 without DuckDB/pandas/pyarrow/numpy or
  ctypes; the cleaning handler uses stdlib `csv` plus the pure-Python Parquet writer in
  `lambdas/parquet_writer.py` (UTF-8 string columns, uncompressed, one row group). Keep
  `common.py` and `parquet_writer.py` packaged in each handler zip. Tests read the
  bronze Parquet with PyArrow (`pyarrow==26.0.1`).
- SNS email subscriptions are accepted/published but not delivered by the emulator; use
  the `etl-notifications-sink` queue to verify notifications locally.
- The emulator state is in-memory and resets on restart.
- StackPort has no login; keep it bound to `127.0.0.1:${STACKPORT_UI_PORT:-8088}`.
  It must share the emulator's network namespace (Compose `network_mode: service:aws-emulator`
  or minikube sidecar) because the emulator certificate only covers loopback names, and
  it reads the generated CA/credentials from `.runtime/aws-emulator` (Compose) or the
  shared PVC (minikube).
