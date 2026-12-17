# Versions

Pinned on 2026-12-14; StackPort console added on 2026-12-17.

| Component | Version / pin | Notes |
|---|---|---|
| Base image | `public.ecr.aws/amazonlinux/amazonlinux:2023-minimal@sha256:61651abb4788ccd16a5b9425e6f0827798b9750ec9d038b2e8c23181972edcfa` | Digest-pinned |
| AWS Emulator | `1.0.1233-1` | RPM from `LTS/latest` |
| AWS Emulator RPM SHA256 | `3cf84d5220171cb53a6668aef2548af9c718fe52489cb2c2f6456aa797c5cc4f` | Checksum pins the moving `LTS/latest` URL |
| Built image | `dataops/aws-emulator:1.0.1233` | Local build |
| StackPort | `davireis/stackport:0.4.16@sha256:65aa8402c2340da856b84e6a6e500e274d7616645034756e73dfa9edb0649b58` | Community web console (MIT), multi-arch manifest list |
| Python | 3.12+ (tested on 3.13.18) | Local test venv |
| boto3 | `1.44.23` | `requirements.txt` |
| botocore | `1.44.23` | `requirements.txt` |
| pyarrow | `26.0.1` | `requirements.txt`; tests read bronze Parquet |
| pytest | `9.2.0` | `requirements.txt` |

## Upgrade notes

- The package download host exposes only `LTS/latest`; the SHA256 pin guarantees
  reproducible content. A versioned URL returns 403.
- To upgrade, download the new RPM, record the new version and SHA256, rebuild the
  image, and re-run `make up` and `make test`.
- The emulator certificate SAN covers `localhost`, `127.0.0.1`, and `::1` only.
  In-cluster clients using the Service DNS name `aws-emulator` will fail TLS
  hostname validation. Use `kubectl port-forward` for host tests or a sidecar.
