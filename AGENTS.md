# AGENTS.md

This repository is the implementation shell for **DataOps Lab 01 — AWS API local**.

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

Shell only. No implementation. `make up` is a placeholder. The README contains the lab architecture in Mermaid.

## Rules

- No real AWS resources or credentials.
- Pin the AWS Emulator release, image digest, and RPM version.
- Disable telemetry.
- Keep the control plane and data plane separate: this lab is control plane only.
- Do not test IAM or policy security against the emulator.
- Update the README Mermaid diagram if the implementation changes the architecture.
- Update the umbrella handoff when the lab state changes.

## Next task

1. Pin an AWS Emulator release.
2. Build a Docker image from the pinned RPM.
3. Add Docker Compose and minikube manifests.
4. Mount a shared volume for the generated CA and credentials.
5. Add bootstrap and smoke-test scripts.
6. Document the in-memory reset and IAM limitations.
