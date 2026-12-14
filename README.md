# DataOps Lab 01 — AWS API local

[![Status](https://img.shields.io/badge/status-shell-lightgrey)](#)
[![Part of dataops](https://img.shields.io/badge/part%20of-dataops-blue)](https://github.com/jonathangueedes/dataops)

> **Status:** shell. This repository contains the structure and architecture only.
> Part of the [dataops](https://github.com/jonathangueedes/dataops) platform.

## Goal

Run the official AWS Emulator locally and provide a reproducible AWS API control plane for the other labs.

## Architecture

```mermaid
flowchart LR
  CLI["AWS CLI / boto3 / SDK"] -->|"HTTPS + SigV4"| EMU["AWS Emulator :9297"]
  EMU --> S3[("S3")]
  EMU --> SQS[("SQS")]
  EMU --> SNS[("SNS")]
  EMU --> DDB[("DynamoDB")]
  EMU --> L["Lambda"]
  EMU --> SFN["Step Functions"]
  EMU -. "generated CA + credentials" .-> CLI
```

## Scope

- Pin an AWS Emulator release and build a reproducible image.
- Run it with Docker Compose and a minikube profile.
- Bootstrap S3, SQS, SNS, DynamoDB, Lambda, and Step Functions resources.
- Smoke tests for each service.
- Documentation for the generated CA, credentials, and in-memory state.

## Repository layout

```text
.
├── manifests/     # Compose and Kubernetes manifests
├── scripts/       # bootstrap, wait, and cleanup scripts
├── tests/         # smoke tests
├── docs/          # notes and decisions
├── Makefile
├── .env.example
└── README.md
```

## Acceptance criteria

- `make up` starts the emulator and `make down` removes it.
- `aws sts get-caller-identity` returns the emulator account.
- A bucket, queue, topic, table, function, and state machine can be created and read back.
- Lambda can be invoked and Step Functions reaches a terminal state.
- A restart returns a clean, empty state.

## Out of scope

- IAM and bucket policy enforcement.
- Multi-account and multi-region isolation.
- Persistence.
- Real Spark or EMR compute.

## Links

- [Umbrella repository](https://github.com/jonathangueedes/dataops)
- [Lab charter](https://github.com/jonathangueedes/dataops/blob/main/labs/01-aws-api/README.md)
- [Architecture decision: AWS Emulator](https://github.com/jonathangueedes/dataops/blob/main/docs/decisions/0002-aws-emulator.md)
