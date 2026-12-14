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

In scope: S3, SQS, SNS, DynamoDB, Lambda, Step Functions, generated CA/credentials, smoke tests, Docker Compose, minikube.

## Current state

Implemented. The Compose path is tested with `make up`, `make test`, and `make down`.
The minikube manifests are present; the host test path uses `kubectl port-forward`
because the generated certificate SAN does not include the Service DNS name.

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

- SNS to SQS delivery requires a queue policy allowing `sns.amazonaws.com`.
- Lambda requires an IAM role with a trust policy and waits for state `Active`.
- DynamoDB creates tables asynchronously; use the `table_exists` waiter.
- The emulator state is in-memory and resets on restart.
