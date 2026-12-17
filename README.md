# DataOps Lab 01 — AWS API local

[![Status](https://img.shields.io/badge/status-implemented-brightgreen)](#)
[![Part of dataops](https://img.shields.io/badge/part%20of-dataops-blue)](https://github.com/jonathangueedes/dataops)

> **Status:** implemented with Docker Compose and minikube manifests.
> Part of the [dataops](https://github.com/jonathangueedes/dataops) platform.

## Goal

Run the official AWS Emulator locally and provide a reproducible AWS API control plane for the other labs, including an event-driven, Python-only ETL reference flow and a local web console (StackPort).

## Architecture

```mermaid
flowchart LR
  CLI["AWS CLI / boto3 / pytest"] -->|"HTTPS + SigV4"| EMU["AWS Emulator :9297"]
  BROWSER["Browser"] -->|"HTTP :8088"| SP["StackPort console"]
  SP -->|"HTTPS + SigV4 (shared loopback)"| EMU

  subgraph BASELINE["Baseline resources"]
    EMU --> S3[("S3 lab-raw / lab-curated")]
    EMU --> SQS[("SQS lab-events")]
    EMU --> SNS[("SNS lab-alerts")]
    EMU --> DDB[("DynamoDB lab-state")]
    EMU --> ECHO["Lambda lab-echo"]
    EMU --> PIPE["Step Functions lab-pipeline"]
  end

  subgraph ETL["Event-driven ETL"]
    landing[("S3 landing")] -->|"ObjectCreated notification"| events[("SQS landing-events")]
    events -->|"event source mapping"| start["Lambda etl-start"]
    start -->|"StartExecution"| sfn["Step Functions etl-pipeline"]
    sfn --> pre["Lambda pre_update_catalog"]
    pre --> catalog[("DynamoDB etl-catalog")]
    sfn --> clean["Lambda clean_data"]
    clean --> bronze[("S3 bronze")]
    sfn --> update["Lambda update_catalog"]
    update --> catalog
    sfn --> notify["Lambda notify"]
    notify --> topic[("SNS etl-notifications")]
    topic --> email["email subscription"]
    topic --> sink[("SQS etl-notifications-sink")]
  end

  EMU -. "generated CA + credentials" .-> CLI
  EMU -. "generated CA + credentials" .-> SP
```

## Event-driven ETL flow

The lab also provisions a complete event-driven pipeline that exercises every emulated
service together:

1. A CSV file is uploaded to the `landing` S3 bucket.
2. The `s3:ObjectCreated:*` notification publishes an event to the `landing-events` SQS queue.
3. The queue's Lambda event source mapping invokes `etl-start`.
4. `etl-start` starts an execution of the `etl-pipeline` Step Functions state machine.
5. `PreUpdateCatalog` (`etl-pre-update-catalog`) reads object metadata, records the table
   in DynamoDB `etl-catalog` with status `IN_PROGRESS`, and stores the `run_id`.
6. `CleanData` (`etl-clean-data`) reads the landing CSV, trims values, removes rows with
   null/empty fields, drops duplicate rows, and writes the result as Parquet to
   `s3://bronze/<table_name>/<filename>.parquet`.
7. On success, `UpdateCatalogSuccess` writes status `SUCCESS` and metrics (`rows_in`,
   `rows_out`, `rows_dropped`, `columns`, `engine`) to `etl-catalog`; then
   `NotifySuccess` publishes to the `etl-notifications` SNS topic.
8. On failure, the Catch branch runs `UpdateCatalogFailure` (status `FAILED`, `error`,
   `cause`), then `NotifyFailure` publishes to SNS, and the execution ends in the
   `ETLFailed` state.

`table_name` is derived from the uploaded filename stem (lowercase, non-alphanumerics
become `_`). The SNS topic has an email subscription (`NOTIFICATION_EMAIL`, default
`dataops-lab@example.com`) and a local `etl-notifications-sink` SQS queue so tests can
assert delivery. The emulator accepts the email subscription and publish calls but does
not deliver real emails.

The cleaning handler auto-detects the engine at runtime and always writes Parquet:

- **DuckDB** if installed (ideal on real AWS via a layer/container image) writes Parquet
  directly with `COPY ... (FORMAT PARQUET)`;
- **pandas** fallback if installed cleans in pandas and serializes with the Parquet
  writer;
- **stdlib `csv` + pure-Python Parquet writer** (`lambdas/parquet_writer.py`) is active
  in the local emulator because its embedded Lambda runtime is CPython 3.12 without
  DuckDB, pandas, pyarrow, or ctypes.

The local writer emits valid Parquet files with UTF-8 string columns, required fields,
one row group, and uncompressed PLAIN data pages. They are readable by PyArrow, DuckDB,
pandas, Spark, Trino, and Athena. `ContentType` is
`application/vnd.apache.parquet` and catalog `engine` reports `stdlib-parquet`,
`duckdb-parquet`, or `pandas-parquet`. Downstream layers can cast numeric columns or
change compression/schema when needed.

The cleaning rules are intentionally simple and didactic: header whitespace is trimmed;
row values are trimmed; rows with any `null`-like token (`null`, `none`, `nan`, `na`,
`n/a`, `undefined`, or empty) are dropped; exact duplicate rows are removed; if no valid
rows remain the execution fails with a clear error. Only `.csv` objects are supported as
landing input.

## Web console — StackPort

The Compose stack and minikube manifest include
[StackPort](https://github.com/DaviReisVieira/stackport) `v0.4.16`, a community
web console for AWS Emulator (MIT; not affiliated with AWS). It is part of
`make up` and is available at:

- **http://127.0.0.1:8088** (override with `STACKPORT_UI_PORT` in `.env`)

The console connects to the emulator's HTTPS API using the generated CA and
credentials; no keys need to be copied. It exposes dedicated views for S3,
DynamoDB, SQS, SNS, Lambda, Step Functions, IAM, and an API Explorer, with
write operations enabled by default (`STACKPORT_ALLOW_WRITES=false` for
read-only).

End-to-end walkthrough through the UI:

1. Open **S3** → `landing` → upload a CSV (for example `demo_orders.csv`):

   ```csv
   id,name,amount
   1,Ana,10
   2,,20
   3,Bruno,30
   1,Ana,10
   ```

2. The S3 `ObjectCreated` notification triggers `landing-events` → `etl-start` →
   Step Functions `etl-pipeline`.
3. Open **DynamoDB** → `etl-catalog` → item `demo_orders`: status moves from
   `IN_PROGRESS` to `SUCCESS` with `rows_in=4`, `rows_out=2`, `rows_dropped=2`.
4. Open **S3** → `bronze` → `demo_orders/demo_orders.parquet` to see the cleaned
   Parquet object (download/inspect with PyArrow or DuckDB; the console lists its size
   and metadata).
5. Open **Step Functions** → `etl-pipeline` to inspect the execution history.
6. Open **SNS** → `etl-notifications` and **SQS** → `etl-notifications-sink`
   to inspect the success notification (the emulator does not send real email).

Uploading a non-CSV such as `bad_demo.txt` follows the failure branch: catalog
`FAILED`, Step Functions execution `FAILED`, SNS failure message, no bronze
object. The console has no login and is published only on `127.0.0.1`; do not
expose it to a network. See [docs/console.md](docs/console.md) for the project
evaluation and integration notes.

## Quickstart — Docker Compose

```bash
make up     # build image, start emulator + StackPort, bootstrap resources
make test   # pytest smoke tests (13 tests)
make down   # stop and remove runtime state
```

Open **http://127.0.0.1:8088** for the StackPort console.

The emulator is **in-memory**: stopping it deletes all resources. `make up` recreates
the baseline resources (StackPort comes up automatically).

Generated CA and credentials are written to `.runtime/aws-emulator/9297/` and are
ignored by Git. They change on every start.

## Quickstart — minikube

```bash
minikube start
make up-minikube   # build, load image, apply manifests, port-forward 9297 + 8088, bootstrap
make test
make down-minikube
```

The console is forwarded to **http://127.0.0.1:8088** on this path too.

The generated certificate SAN covers `localhost`, `127.0.0.1`, and `::1` only.
The minikube path therefore uses `kubectl port-forward` for host tests. In-cluster
clients using the Service DNS name need a sidecar or a TLS proxy.

## Baseline resources

- S3 buckets: `lab-raw`, `lab-curated`
- SQS queue: `lab-events`
- SNS topic: `lab-alerts` subscribed to `lab-events` (queue policy allows delivery)
- DynamoDB table: `lab-state`
- Lambda: `lab-echo` (Python 3.12)
- Step Functions: `lab-pipeline` (Pass state)

## Event-driven ETL resources

Created by `scripts/bootstrap_etl.py` (idempotent, run by `make up` and
`make up-minikube`):

| Resource | Name | Purpose |
|---|---|---|
| S3 bucket | `landing` | Source CSV landing zone |
| S3 bucket | `bronze` | Cleaned CSV output |
| SQS queue | `landing-events` | Receives S3 object-created notifications |
| SQS queue | `etl-notifications-sink` | Local sink for SNS verification |
| SNS topic | `etl-notifications` | Success/failure notifications (email + sink) |
| DynamoDB table | `etl-catalog` | Table metadata and ETL status by `table_name` |
| Lambda | `etl-start` | Starts the state machine from SQS events |
| Lambda | `etl-pre-update-catalog` | Writes `IN_PROGRESS` metadata |
| Lambda | `etl-clean-data` | Cleans CSV and writes Parquet to `bronze` |
| Lambda | `etl-update-catalog` | Writes `SUCCESS`/`FAILED` status and metrics |
| Lambda | `etl-notify` | Publishes to SNS |
| Step Functions | `etl-pipeline` | Orchestrates success and failure branches |
| IAM roles | `etl-lambda-role`, `etl-sfn-role` | Scoped invoke, S3, SQS, SNS, DynamoDB, SFN permissions |

## Repository layout

```text
.
├── Dockerfile
├── requirements.txt
├── lambdas/
│   ├── common.py
│   ├── parquet_writer.py
│   ├── start_etl/handler.py
│   ├── pre_update_catalog/handler.py
│   ├── clean_data/handler.py
│   ├── update_catalog/handler.py
│   └── notify/handler.py
├── manifests/
│   ├── compose/docker-compose.yml
│   └── minikube/{namespace,pvc,deployment,service,networkpolicy}.yaml
├── scripts/
│   ├── build-image.sh
│   ├── up-compose.sh
│   ├── up-minikube.sh
│   ├── down.sh
│   ├── down-minikube.sh
│   ├── wait-for-health.sh
│   ├── bootstrap.py
│   ├── bootstrap_etl.py
│   ├── etl_setup.py
│   ├── emulator_env.py
│   ├── aws_helpers.py
│   └── smoke-test.sh
├── tests/
│   ├── conftest.py
│   ├── test_health.py
│   ├── test_s3.py
│   ├── test_sqs_sns.py
│   ├── test_dynamodb.py
│   ├── test_lambda_sfn.py
│   ├── test_etl_flow.py
│   └── test_console.py
├── docs/
│   ├── console.md
│   ├── runbook.md
│   └── versions.md
├── SPEC.md
├── AGENTS.md
└── Makefile
```

## Tested services

| Service | Test |
|---|---|
| STS | Caller identity is account `000000000000` |
| S3 | Create, put, get, list, delete |
| SQS | Create, send, receive, delete |
| SNS → SQS | Publish delivers to a subscribed queue with queue policy |
| DynamoDB | Create, wait active, put, get, delete |
| Lambda | Create Python 3.12 function, wait active, invoke |
| Step Functions | Create state machine, start execution, reach `SUCCEEDED` |
| S3 → SQS → Lambda → SFN | Landing upload triggers `etl-start` and runs `etl-pipeline` |
| ETL success path | Catalog reaches `SUCCESS`, cleaned Parquet object written to `bronze` and readable by PyArrow, SNS notification delivered |
| ETL failure path | Unsupported file reaches `FAILED`, no `bronze` object, SNS failure notification delivered |
| StackPort console | `/api/health` connected to `aws-emulator`; S3 buckets, DynamoDB tables, Lambda functions, and state machines listed |

`make test` runs 13 pytest tests.

## Limitations

- StackPort is a community project (not an official AWS console); it has no login
  and can mutate resources, so it is bound to `127.0.0.1` only.

- IAM identity policies are partially enforced for Lambda execution roles in the
  emulator, but this is not a full security-boundary test bed (no complete KMS,
  condition-key, or account-guardrail semantics). Do not use it for security testing.
- In-memory, single account, single region, no persistence.
- No prebuilt image; built from a pinned RPM checksum.
- Telemetry disabled in the image and manifests.
- Emulator certificate SAN does not cover the in-cluster Service DNS name.
- The embedded Lambda runtime has no DuckDB/pandas/pyarrow/numpy and no `ctypes`;
  `clean_data` uses the stdlib CSV cleaning + pure-Python Parquet writer locally
  (UTF-8 string columns, uncompressed). On a real AWS Lambda layer/container with
  DuckDB or pandas it automatically uses those engines instead.
- SNS email subscriptions are accepted and published but not delivered by the emulator;
  tests use `etl-notifications-sink` to verify notifications.

## Links

- [Umbrella repository](https://github.com/jonathangueedes/dataops)
- [Lab charter](https://github.com/jonathangueedes/dataops/blob/main/labs/01-aws-api/README.md)
- [Implementation specification](SPEC.md)
- [Versions](docs/versions.md)
- [Web console evaluation](docs/console.md)
- [Runbook](docs/runbook.md)
- [AWS Emulator evaluation](https://github.com/jonathangueedes/dataops/blob/main/docs/aws-emulator.md)
