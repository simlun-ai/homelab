# Homelab

This repository defines and documents my planned homelab infrastructure: four Talos Linux Kubernetes clusters with distinct responsibilities. **Trust** and **Backup** provide supporting infrastructure, while **Pi** and **Metal** host the primary workloads.

## Goals

- **Expect disk failures, not major interruptions.** Design storage and workload placement to tolerate ordinary disk failures without major service disruption.
- **Passwordless clusters.** YubiKeys serve as tiny HSMs holding a golden secret. Other keys and secrets ultimately derive from it, either directly through the YubiKeys or through OpenBao.
- **Separate supporting services from applications.** Trust and Backup are auxiliary; Pi provides efficient, always-on home automation, while Metal handles heavier workloads.

## Clusters

| Cluster | Purpose | Expected workloads |
| --- | --- | --- |
| **Trust** | Independent root of trust for the other clusters. | OpenBao and its minimal supporting services. |
| **Backup** | Backup and recovery infrastructure. | Garage for backup storage. |
| **Pi** | Small, low-power primary workload cluster. | Home Assistant, Zigbee2MQTT, and other home automation services. |
| **Metal** | Larger, high-performance primary workload cluster. | Frigate, Immich, Crypto, media services, databases, and other compute- or storage-intensive applications. |

Start with the [installation plan and TODO list](docs/installation/README.md). See the [cluster architecture](docs/clusters.md) and [network overview](docs/network.md) for the design.

## Checkout

Clone this repository, then initialize the shared code submodule:

```sh
git clone https://github.com/simlun-ai/homelab.git
cd homelab
git submodule update --init --recursive -- tools/homelab-hsm
```

Installation and tests do not require the private records checkout. Operators initialize
`secrets/wrapped` separately; see [checkout and record updates](docs/security/encrypted-record-storage.md#checkout-and-updates).

## Workstation Python

Use Python 3.13 or 3.14 on Linux. Run these commands from the repository root
after initializing the public submodule. Installation requires network access.

```sh
make python-tools
make python-check
```

Use `make python` for an interactive interpreter or a script on standard input.
For example, check the installed SDK without contacting a service.

```sh
make python <<'PY'
import boto3
print(boto3.__version__)
PY
```

Make selects the [shared environment](docs/layout.md#workstation-python)
for administration, including inside cluster admin sessions. No shell
activation is needed. Rerun `make python-tools` after changing the
[requirements](requirements.txt) or the pinned HSM submodule. When upgrading,
start a fresh admin session after setup. The old virtualenv is left untouched.

The optional [Trust KMS probes and rehearsals](support/hsm/README.md#trust-kms-loopback-rehearsal)
have a separate setup. Run `make -C support/hsm kms-rehearsal-tools` once
before using them, even if the old environment included gRPC.

## Checks

Run `make ci` with Docker Buildx/BuildKit to run Ruff, Pyright, ansible-lint, helper tests, Ansible validation,
and script syntax checks in parallel. Only the public code submodule is needed.
See [CI instructions](ci/README.md) for prerequisites, individual targets, and scope.
