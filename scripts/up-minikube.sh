#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

mkdir -p .runtime/aws-emulator
chmod 700 .runtime/aws-emulator

console_port="${STACKPORT_UI_PORT:-8088}"

minikube image load dataops/aws-emulator:1.0.1233
kubectl apply -f manifests/minikube/namespace.yaml
kubectl apply -f manifests/minikube/pvc.yaml
kubectl apply -f manifests/minikube/networkpolicy.yaml
kubectl apply -f manifests/minikube/service.yaml
kubectl apply -f manifests/minikube/deployment.yaml
kubectl -n dataops-lab-01 rollout status deployment/aws-emulator --timeout=240s

pod="$(kubectl -n dataops-lab-01 get pod -l app=aws-emulator -o jsonpath='{.items[0].metadata.name}')"

for _ in $(seq 1 60); do
  if kubectl -n dataops-lab-01 exec "$pod" -c aws-emulator -- test -f /home/emulator/.aws/emulator/9297/ca.pem >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

mkdir -p .runtime/aws-emulator/9297
chmod 700 .runtime/aws-emulator .runtime/aws-emulator/9297

for file in ca.pem config emulator_credentials truststore.p12; do
  kubectl -n dataops-lab-01 exec "$pod" -c aws-emulator -- cat "/home/emulator/.aws/emulator/9297/$file" \
    > ".runtime/aws-emulator/9297/$file"
done
chmod 600 .runtime/aws-emulator/9297/emulator_credentials .runtime/aws-emulator/9297/truststore.p12

if [[ -f .runtime/aws-emulator/port-forward.pid ]]; then
  kill "$(cat .runtime/aws-emulator/port-forward.pid)" 2>/dev/null || true
fi

nohup kubectl -n dataops-lab-01 port-forward svc/aws-emulator \
  9297:9297 "${console_port}:8080" \
  > .runtime/aws-emulator/port-forward.log 2>&1 &
echo $! > .runtime/aws-emulator/port-forward.pid

bash scripts/wait-for-health.sh

if [[ ! -x .venv/bin/python ]]; then
  echo "Missing .venv. Run 'make venv' first." >&2
  exit 1
fi

.venv/bin/python scripts/bootstrap.py
.venv/bin/python scripts/bootstrap_etl.py

console_url="http://127.0.0.1:${console_port}"
console_ready=0
for _ in $(seq 1 60); do
  if curl -fsS "${console_url}/api/health" >/dev/null 2>&1; then
    console_ready=1
    break
  fi
  sleep 1
done

if [[ "$console_ready" -ne 1 ]]; then
  echo "StackPort console did not become healthy at ${console_url}" >&2
  exit 1
fi

echo "stackport console ready at ${console_url}"
