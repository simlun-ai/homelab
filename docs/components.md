# Components

Cluster entries are **planned** placements at the catalog version, not deployed versions or [operational pins](layout.md#tool-versions-and-command-scopes). Blank means placement is unspecified. Immich and Frigate's Metal assignments are tentative, inferred from [dedicated storage pools](inventory.md#workers).

## Infrastructure

Trust ran ZFS extension `2.4.4-v1.14.5` and loaded the kernel module on
2026-11-17. See the [verification record](experiments/trust/bootstrap-notes.md#zfs-extension-and-module-verification-2026-11-17).
Backup verified the extension in its [v1.14.8 boot](installation/03-backup.md#boot-the-zfs-enabled-image).

| Component | Latest version | Trust | Backup | Pi | Metal |
| --- | --- | --- | --- | --- | --- |
| Talos | [v1.14.8](https://github.com/siderolabs/talos/releases/tag/v1.14.8) | [v1.14.6](../clusters/trust/talos/release.json) | [v1.14.8](../clusters/backup/talos/release.json) | v1.14.2 | v1.14.2 |
| Piraeus Operator | v2.12.0 |  |  | v2.12.0 | v2.12.0 |
| ZFS (Talos system extension) | v2.4.4 | v2.4.4 | v2.4.4 | v2.4.4 | v2.4.4 |
| Cilium | v1.20.2 |  |  | v1.20.2 | v1.20.2 |
| Flannel | v0.28.10 | v0.28.10 | v0.28.9 |  |  |
| [MetalLB](installation/trust-metallb.md) | v0.16.2 | v0.16.2 | [v0.16.2](installation/03-backup.md#install-and-verify-backup-metallb) |  |  |
| Traefik | [v3.8.1](https://github.com/traefik/traefik/releases/tag/v3.8.1) | v3.7.14 | [v3.8.1, chart 43.2.0](installation/03-backup.md#install-and-verify-backup-traefik) |  |  |
| kube-prometheus-stack (Helm chart) | v92.3.0 |  |  | v92.3.0 |  |
| Loki | v3.7.8 |  |  | TBD (if deployed) |  |
| ZFS LocalPV | v2.11.2 | v2.11.2 | [v2.11.2](installation/03-backup.md#install-and-verify-backup-zfs-localpv) |  |  |
| [OpenBao](installation/trust-openbao.md) | v2.7.3 | v2.7.3 (Helm chart 0.30.8) |  |  |  |
| [Zot](installation/trust-zot.md) | v2.1.23 | Verified (Helm chart 0.1.134) |  |  |  |
| [Talos KMS adapter](security/security.md#talos-kms-adapter) (repository-owned Python service) | TBD | Planned deployments for Backup, Pi, and Metal |  |  |  |
| OpenTofu | v1.13.9 | v1.13.9 (infrastructure and workload roots) | v1.13.9 (infrastructure and workload roots) |  |  |
| External Secrets Operator | v2.11.0 | [v2.11.0, OpenBao sync verified](installation/trust-workload-secrets.md) | [v2.11.0, Garage secret sync verified](installation/03-backup.md#configure-the-garage-reader-identity) | v2.11.0 | v2.11.0 |
| [cert-manager](installation/trust-cert-manager.md) | v1.21.2 | v1.21.2 | [v1.21.2, readiness verified](installation/03-backup.md#install-and-verify-backup-cert-manager) | v1.21.2 planned | v1.21.2 planned |
| Garage | v2.4.1 |  | v2.4.1, chart 0.4.0. [Persistence](installation/03-backup.md#garage-deployment-and-persistence-results) and [S3 over HTTPS](installation/03-backup.md#garage-https-results) verified |  |  |
| PostgreSQL | v18.6 |  |  |  |  |
| Headlamp | v0.45.0 | [v0.45.0, viewer login verified](installation/trust-headlamp.md) | [v0.45.0, viewer login verified](installation/03-backup.md#backup-headlamp-results) | v0.45.0 | v0.45.0 |
| Metrics Server | v0.9.1 | v0.9.1 | [v0.9.1 configured, deployment pending](installation/03-backup.md#install-and-verify-backup-metrics-server) | — | — |

## Workloads

| Component | Latest version | Trust | Backup | Pi | Metal |
| --- | --- | --- | --- | --- | --- |
| Zigbee2MQTT | v2.14.2 |  |  |  |  |
| Home Assistant | 2026.10.0 |  |  |  |  |
| Immich | v3.3.1 |  |  |  | v3.3.1 |
| Syncthing | v2.1.6 |  |  |  |  |
| Jellyfin | v12.2 |  |  |  |  |
| Frigate NVR | v0.18.0 |  |  |  | v0.18.0 |

## Management tooling and supporting hosts (planned)

| Tool / OS | Version |
| --- | --- |
| Make, Bash | TBD. |
| Python (parent helpers) | 3.13–3.14 on Linux; the HSM code submodule maintains its own support range. |
| Ruff | Development-only Python lint/format checks; pinned in [pyproject.toml](../pyproject.toml) and the CI tool stage. |
| Pyright / Node.js | Development-only strict Python type checks; Pyright 1.1.414 / Node 24.19.0 in the CI tool stage. |
| ansible-lint | Development-only Ansible checks; 26.10.1, with the operational ansible-core pin and the `safety` profile. |
| Docker with Buildx/BuildKit | Root `make ci` validation; [CI prerequisites](../ci/README.md). |
| Python cryptography (HKDF/AESGCM), constrained RFC 8785 serialization | Initial [v1 wrapping helper](security/security.md#challenges-derivation-and-wrapped-credentials); step 00 pins live in [the code project’s pyproject.toml](../tools/homelab-hsm/homelab_secrets/pyproject.toml). |
| YubiKey Manager Python SDK | Selected for [step 00](installation/00-yubikey-setup.md); version pinned in [the code project’s pyproject.toml](../tools/homelab-hsm/homelab_secrets/pyproject.toml), physical-device verification passed on all four tokens on 2026-11-04. |
| kubectl, talosctl, Helm, OpenBao CLI (`bao`) | [Trust client pins](../clusters/trust/versions.yaml) and [scoped acquisition](../clusters/trust/README.md#scoped-tools-and-validation) implemented for Linux. [Backup client pins](../clusters/backup/versions.yaml) cover `talosctl` and `kubectl`. |
| OpenTofu CLI (`tofu`) | [Trust](../clusters/trust/versions.yaml) and [Backup](../clusters/backup/versions.yaml) both pin v1.13.9. |
| [pftf/RPi4 EDK2 UEFI firmware](https://github.com/pftf/RPi4) | v1.53 verified on the [Trust Pi 4](installation/02-trust.md#prepare-boot-media). |
| Raspberry Pi OS Lite | 64-bit; exact image release TBD. Selected for all UPS coordinators on microSD; [base setup](../runbooks/ups-coordinator-base-setup.md). |
| Ansible | ansible-core and dependencies pinned in [requirements.txt](../support/ups/requirements.txt); base bootstrap implemented, hardware verification pending. |
| nftables, unattended-upgrades | Raspberry Pi OS repository versions; [shared hardening](security/coordinator-hardening.md) implemented, hardware verification pending. |
| [Trust bootstrap KMS](security/security.md#trust-bootstrap-kms) (repository-owned Python gRPC service) | Deployed on the Trust/Backup coordinator. Production TLS authorization, locked RPCs, restart and reauthorization verified from the workstation. Debian APT supplies runtime grpcio/protobuf, cryptography and OpenSSL. |
| Certbot, Cloudflare DNS plugin, OpenSSL, ca-certificates | Raspberry Pi OS/Debian APT versions, installed by the [ACME tools play](../support/ups/ansible/playbooks/kms-acme-tools.yaml). Staging lifecycle and production initialization/certificate-reuse recovery verified; TLS listener integration verified; actual production renewal/expiry pending. |
