# Components

Cluster entries are **planned** placements at the catalog version, not deployed versions or [operational pins](layout.md#tool-versions-and-command-scopes). Blank means placement is unspecified. See the [Pi][pi-work] and [Metal][metal-work] rollout plans and [catalog review][architecture-work]. Immich and Frigate's Metal assignments are tentative, inferred from [dedicated storage pools](inventory.md#workers).

## Infrastructure

Trust ran ZFS extension `2.4.4-v1.14.5` and loaded the kernel module on
2026-11-17.
Backup verified the extension on [v1.14.8](installation/03-backup.md#first-encrypted-boot).
The [pinned installer](installation/03-backup.md#prepare-the-boot-assets) includes ZFS.

| Component | Latest version | Trust | Backup | Pi | Metal |
| --- | --- | --- | --- | --- | --- |
| Talos | [v1.14.8](https://github.com/siderolabs/talos/releases/tag/v1.14.8) | [v1.14.6](../clusters/trust/talos/release.json) | [v1.14.8](../clusters/backup/talos/release.json) | v1.14.2 | v1.14.2 |
| Piraeus Operator | v2.12.0 |  |  | v2.12.0 | v2.12.0 |
| ZFS (Talos system extension) | v2.4.4 | v2.4.4 | v2.4.4 | v2.4.4 | v2.4.4 |
| Cilium | v1.20.2 |  |  | v1.20.2 | v1.20.2 |
| Flannel | v0.28.10 | v0.28.10 | v0.28.9 |  |  |
| [MetalLB](../runbooks/trust-openbao-network.md#metallb-and-dns) | v0.16.2 | v0.16.2 | [v0.16.2](installation/03-backup.md#plan-and-apply-backup-infrastructure) |  |  |
| Traefik | [v3.8.1](https://github.com/traefik/traefik/releases/tag/v3.8.1) | v3.7.14 | [v3.8.1, chart 43.2.0](installation/03-backup.md#plan-and-apply-backup-infrastructure) |  |  |
| kube-prometheus-stack (Helm chart) | v92.3.0 |  |  | v92.3.0 |  |
| Loki | v3.7.8 |  |  | [TBD (if deployed)][pi-work] |  |
| ZFS LocalPV | v2.11.2 | v2.11.2 | [v2.11.2](installation/03-backup.md#plan-and-apply-backup-infrastructure) |  |  |
| [OpenBao](../runbooks/trust-workloads.md) | v2.7.3 | v2.7.3 (Helm chart 0.30.8) |  |  |  |
| [Zot](../runbooks/trust-zot.md) | v2.1.23 | Verified (Helm chart 0.1.134) |  |  |  |
| [Talos KMS adapter](security/security.md#talos-kms-adapter) (repository-owned Python service) | [TBD][architecture-work] | [Deployed for Backup](../runbooks/talos-kms-adapter.md), planned for [Pi][pi-work] and [Metal][metal-work] |  |  |  |
| OpenTofu | v1.13.9 | v1.13.9 (infrastructure and workload roots) | v1.13.9 (infrastructure and workload roots) |  |  |
| External Secrets Operator | v2.11.0 | [v2.11.0, OpenBao sync verified](../runbooks/workload-secrets.md) | [v2.11.0, Garage secret sync verified](../runbooks/workload-secrets.md#backup-eso-reader-access) | v2.11.0 | v2.11.0 |
| [cert-manager](../runbooks/trust-cert-manager.md) | v1.21.2 | v1.21.2 | [v1.21.2, readiness verified](installation/03-backup.md#plan-and-apply-backup-infrastructure) | [v1.21.2 planned][pi-work] | [v1.21.2 planned][metal-work] |
| Garage | [v2.6.0](https://git.deuxfleurs.fr/Deuxfleurs/garage/releases/tag/v2.6.0) |  | v2.6.0 on [chart 0.6.0](../clusters/backup/helm/charts/garage/Chart.yaml). [Browser administration](user-guide.md#garage-administration), [original volume bindings](../runbooks/backup-recovery.md#original-garage-bindings) and [S3 over HTTPS](../runbooks/backup.md#verify-garage-https) verified |  |  |
| PostgreSQL | v18.6 |  |  |  |  |
| Headlamp | v0.45.0 | [v0.45.0, viewer login verified](../runbooks/headlamp.md#trust) | [v0.45.0, viewer login verified](../runbooks/headlamp.md#backup) | v0.45.0 | v0.45.0 |
| Metrics Server | v0.9.1 | v0.9.1 | [v0.9.1, Headlamp metrics verified](installation/03-backup.md#verify-and-publish-backup-infrastructure) | — | — |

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
| Make, Bash | [TBD][architecture-work]. |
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
| Raspberry Pi OS Lite | 64-bit; [exact image release][architecture-work] TBD. Selected for all UPS coordinators on microSD; [base setup](../runbooks/ups-coordinator-base-setup.md). |
| Ansible | ansible-core and dependencies pinned in [requirements.txt](../support/ups/requirements.txt). Base bootstrap verified on `ups-aux`. |
| nftables, unattended-upgrades | Raspberry Pi OS repository versions. [Shared hardening](security/coordinator-hardening.md) verified on `ups-aux`. |
| [Trust bootstrap KMS](security/security.md#trust-bootstrap-kms) (repository-owned Python gRPC service) | Deployed on the Trust/Backup coordinator. Production TLS authorization, locked RPCs, restart and reauthorization verified from the workstation. Debian APT supplies runtime grpcio/protobuf, cryptography and OpenSSL. |
| Certbot, Cloudflare DNS plugin, OpenSSL, ca-certificates | Raspberry Pi OS/Debian APT versions, installed by the [ACME tools play](../support/ups/ansible/playbooks/kms-acme-tools.yaml). On `ups-aux`, staging, production initialization, listener integration and recovery with separate public chain storage passed. The twice-daily timer is active and the manually triggered production check passed. [Timer execution, natural renewal with reload and expired-certificate recovery](../.worklog/doing/automate-trust-coordinator-certificate-renewal.md) still need live verification. |

[pi-work]: ../.worklog/todo/1-planned/prepare-pi-bootstrap.md
[metal-work]: ../.worklog/todo/3-deferred/prepare-metal-bootstrap.md
[architecture-work]: ../.worklog/todo/2-nice-to-have/reconcile-architecture-docs.md
