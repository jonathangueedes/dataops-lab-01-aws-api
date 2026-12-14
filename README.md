# DataOps Lab 01 — AWS API local

[![Status](https://img.shields.io/badge/status-implemented-brightgreen)](#)
[![Part of dataops](https://img.shields.io/badge/part%20of-dataops-blue)](https://github.com/jonathangueedes/dataops)

> **Status:** implemented with Docker Compose and minikube manifests.
> Part of the [dataops](https://github.com/jonathangueedes/dataops) platform.

## Goal

Run the official AWS Emulator locally and provide a reproducible AWS API control plane for the other labs.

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

## Quickstart — Docker Compose

```bash
make up     # build image, start emulator, wait for health, bootstrap resources
make test   # pytest smoke tests
make down   # stop and remove runtime state
```

The emulator is **in-memory**: stopping it deletes all resources. `make up` recreates
the baseline resources.

Generated CA and credentials are written to `.runtime/aws-emulator/9297/` and are
ignored by Git. They change on every start.

## Quickstart — minikube

```bash
minikube start
make up-minikube   # build, load image, apply manifests, port-forward, bootstrap
make test
make down-minikube
```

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

## Repository layout

```text
.
├── Dockerfile
├── requirements.txt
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
│   ├── emulator_env.py
│   ├── aws_helpers.py
│   └── smoke-test.sh
├── tests/
│   ├── conftest.py
│   ├── test_health.py
│   ├── test_s3.py
│   ├── test_sqs_sns.py
│   ├── test_dynamodb.py
│   └── test_lambda_sfn.py
├── docs/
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

## Limitations

- No IAM, bucket policy, or KMS policy enforcement. Do not use for security tests.
- In-memory, single account, single region, no persistence.
- No prebuilt image; built from a pinned RPM checksum.
- Telemetry disabled in the image and manifests.
- Emulator certificate SAN does not cover the in-cluster Service DNS name.

## Links

- [Umbrella repository](https://github.com/jonathangueedes/dataops)
- [Lab charter](https://github.com/jonathangueedes/dataops/blob/main/labs/01-aws-api/README.md)
- [Implementation specification](SPEC.md)
- [Versions](docs/versions.md)
- [Runbook](docs/runbook.md)
- [AWS Emulator evaluation](https://github.com/jonathangueedes/dataops/blob/main/docs/aws-emulator.md)
