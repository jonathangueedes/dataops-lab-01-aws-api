# SPEC — Lab 01: AWS API local

Status: **implemented** (see `README.md`).

## Goal

Provide a reproducible local AWS API control plane for the other labs using the official AWS Emulator, with bootstrap scripts and smoke tests.

## Non-goals

- IAM, bucket policy, KMS policy, or security testing.
- Persistence, multi-account, or multi-region.
- Real Spark, EMR, Glue compute, or production workloads.
- Real AWS credentials or customer data.

## Architecture

```mermaid
flowchart LR
  CLI["AWS CLI / boto3 / pytest"] -->|"HTTPS + SigV4"| EMU["AWS Emulator :9297"]
  EMU --> S3[("S3")]
  EMU --> SQS[("SQS")]
  EMU --> SNS[("SNS")]
  EMU --> DDB[("DynamoDB")]
  EMU --> L["Lambda"]
  EMU --> SFN["Step Functions"]
  EMU -. "generated CA + credentials" .-> CLI
```

## Locked decisions

- **AWS Emulator is control plane only.** MinIO/Trino/Spark own the data plane in other labs.
- Pin the AWS Emulator release and RPM; do not use `LTS/latest` in the final image.
- Telemetry must be disabled.
- Keep authentication on. Do not use `--auth off`.
- In-memory state is expected; bootstrap after every start.
- No prebuilt image from AWS; build from the official RPM.

## Repository structure to create

```text
.
├── Dockerfile
├── .env.example
├── Makefile
├── manifests/
│   ├── compose/
│   │   └── docker-compose.yml
│   └── minikube/
│       ├── namespace.yaml
│       ├── deployment.yaml
│       ├── service.yaml
│       ├── pvc.yaml
│       └── networkpolicy.yaml
├── scripts/
│   ├── build-image.sh
│   ├── up-compose.sh
│   ├── up-minikube.sh
│   ├── wait-for-health.sh
│   ├── bootstrap.sh
│   ├── smoke-test.sh
│   └── down.sh
├── tests/
│   ├── conftest.py
│   ├── test_s3.py
│   ├── test_sqs_sns.py
│   ├── test_dynamodb.py
│   └── test_lambda_sfn.py
└── docs/
    ├── runbook.md
    └── versions.md
```

## Runtime contract

| Item | Required value |
|---|---|
| Image | Built from pinned AWS Emulator RPM |
| Port | `9297` (HTTPS) |
| Health | `GET /__admin/health` returns 200 `ok` |
| Home | `/home/emulator` |
| Bind | `EMULATOR_BIND_ADDRESS=0.0.0.0` |
| Telemetry | `EMULATOR_TELEMETRY=off` |
| Shared volume | `/home/emulator/.aws/emulator/<port>` |
| Region | `us-east-1` |

Client environment:

```text
AWS_ENDPOINT_URL=https://aws-emulator:9297
AWS_CA_BUNDLE=<shared>/ca.pem
AWS_SHARED_CREDENTIALS_FILE=<shared>/emulator_credentials
AWS_CONFIG_FILE=<shared>/config
AWS_DISABLE_HOST_PREFIX_INJECTION=true
AWS_EC2_METADATA_DISABLED=true
AWS_REGION=us-east-1
AWS_DEFAULT_REGION=us-east-1
```

The CA and credentials change on every start. Clients must read the current files from the shared volume.

## Implementation tasks

1. **Pin versions.** Record AWS Emulator release, RPM URL, and image digest in `docs/versions.md`.
2. **Build image.** Add `Dockerfile` based on `amazonlinux:2023-minimal`, install the pinned RPM, set `HOME`, `EMULATOR_BIND_ADDRESS`, and `ENTRYPOINT`.
3. **Compose stack.** Add service with health check, port mapping, volume, and telemetry off.
4. **Minikube manifests.** Namespace, Deployment, Service, PVC, and a restrictive NetworkPolicy.
5. **Readiness.** `wait-for-health.sh` polls `/__admin/health` with the generated CA.
6. **Bootstrap.** Create:
   - S3 buckets `lab-raw`, `lab-curated`;
   - SQS queue `lab-events`;
   - SNS topic `lab-alerts` and an SQS subscription;
   - DynamoDB table `lab-state`;
   - Lambda function `lab-echo` from a small Python zip;
   - Step Functions state machine `lab-pipeline` with a trivial pass state.
7. **Smoke tests.** Implement the test plan below.
8. **Lifecycle.** `make up`, `make test`, `make down`, and rebuild verification.
9. **Docs.** Runbook for CA/credential rotation, in-memory reset, and IAM limitations.

## Test plan

| Test | Expected result |
|---|---|
| `sts get-caller-identity` | Account `000000000000`, emulator ARN |
| S3 create/list/put/get/delete | Round-trip works |
| SQS create/send/receive/delete | Message round-trip works |
| SNS create/subscribe/publish | Message reaches the subscribed SQS queue |
| DynamoDB create/put/get | Item round-trip works |
| Lambda create/invoke | Python function returns expected payload |
| Step Functions create/start/poll | Execution reaches `SUCCEEDED` |
| Restart | Resources disappear; bootstrap recreates them |
| Missing CA/credentials | Client fails clearly and is documented |

## Definition of done

- `make up` starts the emulator and creates baseline resources.
- `make test` passes all smoke tests.
- `make down` removes resources.
- Rebuild from scratch reproduces the same results.
- No secrets or real credentials are committed.
- README explains IAM limitations, in-memory reset, and version pins.

## Open decisions for the implementer

- Exact AWS Emulator release to pin (start with the evaluated release, verify current).
- Compose-only first or minikube at the same time. Prefer Compose first.
- Shared-volume strategy for clients: PVC, sidecar, or init container.
- Architecture: x86_64, aarch64, or both.

## Event-driven ETL extension

The implementation adds an event-driven reference pipeline on top of the baseline
resources:

```mermaid
flowchart LR
  landing[("S3 landing")] -->|"ObjectCreated"| q[("SQS landing-events")]
  q -->|"event source mapping"| start["Lambda etl-start"]
  start --> sfn["Step Functions etl-pipeline"]
  sfn --> pre["Lambda pre_update_catalog"]
  pre --> ddb[("DynamoDB etl-catalog")]
  sfn --> clean["Lambda clean_data"]
  clean --> bronze[("S3 bronze")]
  sfn --> update["Lambda update_catalog"]
  update --> ddb
  sfn --> notify["Lambda notify"]
  notify --> sns[("SNS etl-notifications")]
  sns --> email["email subscription"]
  sns --> sink[("SQS etl-notifications-sink")]
```

- Provisioned idempotently by `scripts/bootstrap_etl.py`.
- CSV landing files are cleaned (trim, drop null/empty rows, deduplicate) using DuckDB
  then pandas then stdlib `csv` fallback; the local emulator Lambda runtime uses stdlib
  plus the pure-Python Parquet writer (`lambdas/parquet_writer.py`).
- Bronze output is Parquet (`s3://bronze/<table_name>/<filename>.parquet`,
  `ContentType=application/vnd.apache.parquet`); catalog engine values are
  `duckdb-parquet`, `pandas-parquet`, or `stdlib-parquet`.
- Catalog status transitions `IN_PROGRESS` → `SUCCESS` or `FAILED`; failure branch ends
  in the `ETLFailed` state; SNS notification is sent in both cases.
- Tests live in `tests/test_etl_flow.py`; the success test reads the bronze object with
  PyArrow and checks schema/rows.

## Web console extension

- StackPort `v0.4.16` (MIT, `davireis/stackport` image pinned by digest) provides a
  local web console at `http://127.0.0.1:8088` (override with `STACKPORT_UI_PORT`).
- Compose: separate `stackport` service sharing the emulator network namespace, with
  the runtime credentials mounted read-only.
- Minikube: sidecar container in the `aws-emulator` pod sharing loopback and the PVC;
  `up-minikube.sh` forwards both 9297 and 8088.
- `make test` runs 13 tests total; `tests/test_console.py` verifies the console health
  endpoint and resource listing through the console API.
- Evaluation and alternatives: `docs/console.md`.

## References

- `AGENTS.md`
- `docs/handoff.md`
- `docs/aws-emulator.md`
- AWS Emulator Docker guide and SDK setup guide.
