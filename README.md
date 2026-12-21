# Homelab

**[User guide](docs/user-guide.md)** · Find services, sign in and configure clients.

**Trust** and **Backup** run on Talos Linux and Kubernetes. [**Pi**](.worklog/todo/1-planned/prepare-pi-bootstrap.md) and
[**Metal**](.worklog/todo/3-deferred/prepare-metal-bootstrap.md) are planned for home automation and other applications.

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

[Install the homelab](docs/installation/README.md) or
[operate and recover an existing system](runbooks/README.md).
See the [cluster architecture](docs/clusters.md) and [network overview](docs/network.md)
for the design and the [work queue](.worklog/todo/) for upcoming work.

## Checkout

Clone this repository, then initialize the shared code submodule:

```sh
git clone https://github.com/simlun-ai/homelab.git
cd homelab
git submodule update --init --recursive -- tools/homelab-hsm
```

## Workstation setup

Use Debian or Ubuntu with Git, Make, the OpenSSH client, CA certificates
and Python 3.13 or 3.14 with `venv`. On Ubuntu 22.04+,
`bash support/ups/install-system-dependencies.sh` installs missing base
packages. If needed, use [pyenv](https://github.com/pyenv/pyenv/wiki#suggested-build-environment)
and `pyenv install -s "$(cat .python-version)"` for the repository's Python.

After [checkout](#checkout), run once from the repository root with network
access independent of the clusters.

```sh
make workstation-tools
```

This sets up the shared Python tools, separate KMS probe and Ansible
environments, and pinned Talos, Kubernetes and OpenTofu clients for Trust
and Backup. It checks the coordinator inventory and playbook syntax locally.
Installing missing system packages such as `apache2-utils` may require sudo.

Setup and tests use only public code. Before handling credentials, initialize
[the private records checkout](docs/security/encrypted-record-storage.md#checkout-and-updates)
with `git submodule update --init -- secrets/wrapped`.

## Workstation Python

Make selects the [shared environment](docs/layout.md#workstation-python)
automatically, including in admin sessions. Use `make python` for a prompt
or a script on standard input. After changing [requirements](requirements.txt)
or the HSM pin, run `make python-tools` and start a fresh admin session.
Setup includes `make python-check`, which also works offline on its own.

## Checks

Run `make ci` with Docker Buildx/BuildKit to run Ruff, Pyright, ansible-lint, helper tests, Ansible validation,
and script syntax checks in parallel. Only the public code submodule is needed.
See [CI instructions](ci/README.md) for prerequisites, individual targets, and scope.
