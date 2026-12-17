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
flow (S3 landing → SQS → Lambda → Step Functions → S3 bronze/DynamoDB catalog/SNS),
generated CA/credentials, smoke tests, Docker Compose, minikube.

## Current state

Implemented. The Compose path is tested with `make up`, `make test` (12 tests), and
`make down`. The event-driven ETL pipeline is provisioned by `scripts/bootstrap_etl.py`
and covered by `tests/test_etl_flow.py`. The minikube manifests are present; the host
test path uses `kubectl port-forward` because the generated certificate SAN does not
include the Service DNS name.

## Rules

- No real AWS resources or credentials.
- Pin the AWS Emulator release, RPM checksum, base image digest, and Python deps.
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
- The embedded Lambda runtime has no DuckDB/pandas; the cleaning handler falls back to
  Python's stdlib `csv` module. Keep `lambdas/common.py` packaged with each handler zip.
- SNS email subscriptions are accepted/published but not delivered by the emulator; use
  the `etl-notifications-sink` queue to verify notifications locally.
- The emulator state is in-memory and resets on restart.
