# Runbook — AWS API local

## Start and stop

```bash
make up      # build, start Compose (emulator + StackPort), bootstrap baseline + ETL resources
make test    # run smoke tests (13 tests)
make down    # stop and remove runtime state
```

The StackPort web console is available at **http://127.0.0.1:8088** after
`make up`. Override the port with `STACKPORT_UI_PORT` in `.env`.

Optional configuration comes from `.env` (see `.env.example`), which `make up` and
`make up-minikube` load automatically:

```bash
cp .env.example .env
# edit NOTIFICATION_EMAIL, STACKPORT_UI_PORT, or STACKPORT_ALLOW_WRITES
```

Minikube path:

```bash
minikube start
make up-minikube   # also port-forwards the console on 127.0.0.1:8088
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

Created by `scripts/bootstrap_etl.py` (also run by `make up` / `make up-minikube`):

- S3 buckets: `landing`, `bronze`
- SQS queues: `landing-events`, `etl-notifications-sink`
- SNS topic: `etl-notifications` (email subscription + `etl-notifications-sink`)
- DynamoDB table: `etl-catalog` (key `table_name`)
- IAM roles: `etl-lambda-role`, `etl-sfn-role`
- Lambdas: `etl-start`, `etl-pre-update-catalog`, `etl-clean-data`,
  `etl-update-catalog`, `etl-notify`
- Step Functions: `etl-pipeline` with success and failure branches

Bootstrap is idempotent; re-running `python scripts/bootstrap_etl.py` updates the
functions, policies, state machine, and S3 notification in place.

## Web console — StackPort

StackPort is included in the Compose stack and as a sidecar in minikube. Open
**http://127.0.0.1:8088** after `make up` / `make up-minikube`.

Quick end-to-end check in the browser:

1. **S3 → landing → Upload object**: upload a CSV with header and data, e.g.
   `demo_orders.csv`:
   ```csv
   id,name,amount
   1,Ana,10
   2,,20
   3,Bruno,30
   1,Ana,10
   ```
2. **DynamoDB → etl-catalog**: item `demo_orders` transitions to `SUCCESS`
   (`rows_in=4`, `rows_out=2`, `rows_dropped=2`, `engine=stdlib-parquet`).
3. **S3 → bronze**: object `demo_orders/demo_orders.parquet` contains the two
   valid, deduplicated rows as Parquet (UTF-8 string columns).
4. **Step Functions → etl-pipeline**: a `SUCCEEDED` execution appears.
5. **SNS → etl-notifications** / **SQS → etl-notifications-sink**: success
   notification payload is visible.
6. Repeat with an unsupported file such as `bad_demo.txt`: catalog and execution
   become `FAILED`, no bronze object, and the failure notification is published.

Useful console details:

- Health/config API (JSON): `curl http://127.0.0.1:8088/api/health`
- The console uses the emulator's generated CA/credentials automatically.
- Set `STACKPORT_ALLOW_WRITES=false` in `.env` for a read-only console.
- Logs: `docker compose -f manifests/compose/docker-compose.yml logs -f stackport`
- The console is third-party (MIT) and has no authentication; it is published
  only on `127.0.0.1`. Do not expose it to a network.
- On minikube, the console is a sidecar in the emulator pod and reaches the API
  through `127.0.0.1:9297` (same pod network namespace).

## Event-driven ETL

Load the generated client environment, upload a CSV to `s3://landing`, and watch
`etl-catalog` transition from `IN_PROGRESS` to `SUCCESS` or `FAILED`:

```bash
set -a
if [[ -f .env ]]; then . ./.env; else . ./.env.example; fi
set +a

.venv/bin/python - <<'PY'
import json, time, boto3

s3 = boto3.client("s3")
ddb = boto3.client("dynamodb")

s3.put_object(
    Bucket="landing",
    Key="demo_orders.csv",
    Body=b"id,name,amount\n1,Ana,10\n2,,20\n3,Bruno,30\n1,Ana,10\n",
)

for _ in range(60):
    item = ddb.get_item(
        TableName="etl-catalog",
        Key={"table_name": {"S": "demo_orders"}},
    ).get("Item")
    if item and item["status"]["S"] in ("SUCCESS", "FAILED"):
        print({k: list(v.values())[0] for k, v in item.items()})
        break
    time.sleep(1)
else:
    raise SystemExit("timed out waiting for ETL")
PY
```

The cleaned object is written as Parquet to
`s3://bronze/demo_orders/demo_orders.parquet`. To verify the file with PyArrow:

```bash
.venv/bin/python - <<'PY'
import io, boto3
import pyarrow.parquet as pq

data = boto3.client("s3").get_object(
    Bucket="bronze", Key="demo_orders/demo_orders.parquet"
)["Body"].read()
table = pq.read_table(io.BytesIO(data))
print(table.schema)
print(table.to_pylist())
PY
```

An unsupported file such as `bad.txt` follows the failure branch: catalog status
`FAILED`, SNS failure notification, no bronze object.

Notes:

- The local Lambda runtime has no DuckDB/pandas/pyarrow/ctypes; the success catalog item
  reports `engine: stdlib-parquet`. The handler uses DuckDB or pandas automatically when
  installed on a real Lambda layer/container.
- The local pure-Python writer stores one row group with uncompressed UTF-8 string
  columns and `ContentType=application/vnd.apache.parquet`.
- The SNS email subscription is accepted by the emulator, but no real email is sent. The
  `etl-notifications-sink` queue receives the published JSON payload for local checks.
- Give the event source mapping a moment after `make up` to start polling; an upload sent
  immediately can take a few seconds to trigger the state machine.

## Troubleshooting

- **Container exits with permission denied**: the bind mount needs the SELinux
  label. Compose uses `:z`; keep it on SELinux hosts.
- **Health check times out**: inspect `docker compose -f manifests/compose/docker-compose.yml logs`.
- **Lambda invoke returns Pending**: wait for `get_function_configuration` to
  report `Active`. `scripts/aws_helpers.py` handles this.
- **SNS does not deliver to SQS**: the queue policy must allow
  `sns.amazonaws.com` to call `sqs:SendMessage` with the topic ARN condition.
- **No credentials found**: run `make up` first; `.runtime/` is ignored by Git.
- **Landing upload does not start the ETL**: confirm the bucket notification and queue
  policy were configured by re-running `python scripts/bootstrap_etl.py`; check the
  `landing-events` event source mapping is enabled; wait a few seconds for polling.
- **No `etl-notifications-sink` message**: check the topic subscription and queue policy,
  and check `etl-catalog` to see whether the execution reached `SUCCESS`/`FAILED`.
- **Catalog shows `engine: stdlib-parquet`**: expected locally; the emulator Lambda
  runtime does not include DuckDB, pandas, or pyarrow. The stdlib path uses the pure
  Python Parquet writer in `lambdas/parquet_writer.py`.
- **StackPort console does not start or port 8088 is busy**: check
  `docker compose -f manifests/compose/docker-compose.yml logs stackport`; set
  `STACKPORT_UI_PORT` in `.env` to another free port and run `make up` again.
- **StackPort shows a connection/TLS error**: confirm `make up` finished; the
  console must reach the emulator on `127.0.0.1:9297`, and the credentials/CA
  files under `.runtime/aws-emulator/9297/` must be readable. Re-running
  `make up` recreates the files after an emulator restart.
- **Minikube port-forward fails**: check the NetworkPolicy. The emulator
  certificate only covers `localhost`/`127.0.0.1`; use the port-forward path.

## Security limitations

- IAM identity policies are partially enforced for Lambda execution roles in the
  emulator, but it is not a full AWS security sandbox (KMS, condition-key, and
  account-level policy semantics are incomplete). Do not use it for security testing.
- StackPort has no login and write operations are enabled by default. It is bound
  to `127.0.0.1` only; never expose port `8088` publicly.
- Do not use real AWS credentials or customer data.
- Keep the emulator private; it listens on localhost in Compose.
- Telemetry is disabled in the image and manifests.

## Minikube limitation

The generated certificate SAN does not include the Kubernetes Service DNS name.
Use `kubectl port-forward` from the host for this lab. For in-cluster clients in
later labs, run the emulator as a sidecar or put a TLS proxy in front of it.
