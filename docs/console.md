# Web console — StackPort

Last evaluated: **2026-12-17**.

## Decision

Use **StackPort** (`DaviReisVieira/stackport`) as the community web console for
AWS Emulator in Lab 01, pinned to `v0.4.16`.

Why it fits:

- Official AWS Emulator support is built in: StackPort discovers the emulator's
  CA and credentials, detects the endpoint as `aws-emulator`, and shows which
  credentials/TLS files it uses.
- Dedicated views for every service in this lab: S3, DynamoDB, SQS, SNS,
  Lambda, Step Functions, IAM, plus API Explorer for everything else.
- Write operations for the end-to-end walkthrough: S3 uploads, DynamoDB edits,
  SQS messages, Lambda invokes, and Step Functions executions.
- Runs as a single multi-arch Docker image (`linux/amd64` and `linux/arm64`)
  with no login; we publish it on `127.0.0.1` only.
- MIT license, active maintenance, and a real issue history.

## Evaluation snapshot

Metrics collected from GitHub on 2026-12-17:

| Project | Stars | Forks | Commits | Closed issues | Open issues | Releases | License | Assessment |
|---|---:|---:|---:|---:|---:|---|---|---|
| **DaviReisVieira/stackport** | 199 | 34 | 237 | 111 | 23 | 16 (latest `v0.4.16`, 2026-12-04) | MIT | Chosen: mature, broad service coverage, AWS Emulator support, Docker image, active fixes and releases |
| D33ptar00p/emulator-ui | 28 | 7 | 7 | 0 | 0 | 2 (latest `v0.1.1`) | Apache-2.0 | New (created 2026-11-12), only 7 commits and no issue history; requires a specific container name/network for AWS Emulator |
| madsid/emulator-console | 5 | 0 | 2 | 0 | 0 | none | Apache-2.0 | Very new (created 2026-12-08), not on npm, requires git clone/Node 22; interesting request tracer but not mature yet |
| Shubham-Bhayaje/aws-emulator-ui | 3 | 0 | 89 | 0 | 0 | none | MIT | Narrow service coverage (S3/SQS/DynamoDB/IAM), no issues/releases; Next.js app needs manual setup |
| Pedroo123/aws-emulator-console | 0 | 0 | 2 | 0 | 0 | none | Apache-2.0 | Prototype; limited create/list/delete operations |
| abcde090/aws-emulator-console | 0 | 0 | 1 | 0 | 0 | none | MIT | Single commit; unproven |

`stackport` has the strongest signal for maturity and relevance to the lab.
Its open issues are mostly feature requests (new service views, global search,
TUI mode), not blockers for the services used here.

## Integration in Lab 01

Compose (`manifests/compose/docker-compose.yml`):

- Runs `davireis/stackport:0.4.16` pinned by digest, as a non-root user, with
  a read-only root filesystem and `cap_drop: ALL`.
- Uses `network_mode: "service:aws-emulator"` because the emulator certificate
  only covers loopback names (`127.0.0.1`, `localhost`, `::1`). Sharing the
  network namespace lets StackPort connect to `https://127.0.0.1:9297`.
- Mounts `.runtime/aws-emulator` read-only at
  `/home/stackport/.aws/emulator`; `STACKPORT_AWS_EMULATOR_DIR` points there.
- The console port is published on the emulator service namespace at
  `127.0.0.1:${STACKPORT_UI_PORT:-8088}` and mapped to StackPort's port `8080`.
- `STACKPORT_ALLOW_WRITES` defaults to `true`; set `false` in `.env` for a
  read-only console.

Minikube (`manifests/minikube/`):

- StackPort runs as a sidecar in the `aws-emulator` pod, sharing loopback with
  the emulator and mounting the PVC read-only at `/var/run/aws-emulator`.
- `make up-minikube` forwards both `9297` (API) and `8088` (console) to the host.

## Security notes

- StackPort has no authentication and can mutate resources; keep it bound to
  `127.0.0.1`. Do not expose it on a LAN or the internet.
- It receives the emulator's generated credentials only inside the container;
  no real AWS credentials are used.
- Do not use the console to test IAM/policy security as if it were real AWS.
