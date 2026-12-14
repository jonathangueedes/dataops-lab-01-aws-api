# Runbook — AWS API local

## Start and stop

```bash
make up      # build, start Compose, wait for health, bootstrap baseline resources
make test    # run smoke tests
make down    # stop and remove runtime state
```

Minikube path:

```bash
minikube start
make up-minikube
make test
make down-minikube
```

## Health and state

- The emulator is **in-memory**. Stopping it deletes every resource.
- Run `make up` to recreate the baseline resources after a restart.
- Health endpoint: `GET https://127.0.0.1:9297/__admin/health`.
- Generated files live in `.runtime/aws-emulator/9297/`:
  - `ca.pem`
  - `emulator_credentials`
  - `config`
  - `truststore.p12`
- Credentials and CA change on every start. Re-run `make up` and let clients read
  the current files; do not cache credentials across restarts.

## Baseline resources

Created by `scripts/bootstrap.py`:

- S3 buckets: `lab-raw`, `lab-curated`
- SQS queue: `lab-events`
- SNS topic: `lab-alerts`, subscribed to `lab-events` (queue policy allows SNS delivery)
- DynamoDB table: `lab-state`
- IAM roles: `lab-lambda-role`, `lab-sfn-role`
- Lambda: `lab-echo` (Python 3.12)
- Step Functions: `lab-pipeline` (Pass state)

## Troubleshooting

- **Container exits with permission denied**: the bind mount needs the SELinux
  label. Compose uses `:z`; keep it on SELinux hosts.
- **Health check times out**: inspect `docker compose -f manifests/compose/docker-compose.yml logs`.
- **Lambda invoke returns Pending**: wait for `get_function_configuration` to
  report `Active`. `scripts/aws_helpers.py` handles this.
- **SNS does not deliver to SQS**: the queue policy must allow
  `sns.amazonaws.com` to call `sqs:SendMessage` with the topic ARN condition.
- **No credentials found**: run `make up` first; `.runtime/` is ignored by Git.
- **Minikube port-forward fails**: check the NetworkPolicy. The emulator
  certificate only covers `localhost`/`127.0.0.1`; use the port-forward path.

## Security limitations

- The emulator does **not** enforce IAM, bucket, or KMS policies like AWS. Do not
  use it for security testing.
- Do not use real AWS credentials or customer data.
- Keep the emulator private; it listens on localhost in Compose.
- Telemetry is disabled in the image and manifests.

## Minikube limitation

The generated certificate SAN does not include the Kubernetes Service DNS name.
Use `kubectl port-forward` from the host for this lab. For in-cluster clients in
later labs, run the emulator as a sidecar or put a TLS proxy in front of it.
