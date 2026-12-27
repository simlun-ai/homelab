# Repository Layout

**Draft structure and [operating conventions][conventions-work].** Proposed paths are repository-relative; they do not establish implementation or deployment.

## Document ownership

| Document | Authoritative content |
| --- | --- |
| [Inventory](inventory.md) | Hardware, node/disk assignments, shared equipment, capacity totals. |
| [Clusters](clusters.md) | Topology, dependencies, services, workload and replica placement. |
| [Network](network.md) | VLANs, addressing, cluster networking, and gateway outage behavior. |
| [Components](components.md) | Software catalog and versions; operational pins remain scope-owned. |
| This document | Directory ownership, tool scopes, provisioning boundaries, operating entry points. |
| [Installation](installation/README.md) | First installation in dependency order, through verification. |
| [Runbooks](../runbooks/README.md) | Shared setup, operation, maintenance, troubleshooting and recovery. |
| [Work queue](../.worklog/todo/) | Pending implementation and verification. |
| [Public secret inventory](../secrets/README.md) | Inventory commands, OpenBao declarations, consumer links and validation. |
| [Security](security/security.md) | Core secrets, YubiKeys, custody, workstation handling, encryption. |
| [YubiKey security](security/yubikey.md) | Identifier format, challenge construction and record maintenance rules. |
| [YubiKey use and recovery](../secrets/yubikey.md) | Bootstrap dependencies, cluster access and credential recovery. |
| [Security work areas](security/security.md#remaining-decisions) | Topic documents under `docs/security/`, recording approved decisions and remaining TBD work. |
| [Backup and restore](backup-and-restore.md) | Backup design, independent recovery dependencies, restore planning. |
| [Emergency Recovery Guide](emergency-recovery-guide.md) | Standalone, non-secret recovery instructions. |

Keep details in their owning document and link from other documents. The recovery guide must retain enough recovery instructions to work independently.

## Proposed root layout

| Path | Responsibility |
| --- | --- |
| `/README.md` | Brief overview, dependency order, and links to cluster READMEs, docs, and runbooks. |
| `/AGENTS.md` | Repository editing rules. |
| `/.worklog/{todo,doing,done}/` | Queued tasks grouped by priority, active worklogs, and numbered completion records. See the [worklog rules](../AGENTS.md#keep-task-worklogs). |
| `/.archive/YYYY-MM-DD/` | Historical documents, grouped by the date they moved and filed under their original repository paths. |
| `/Makefile` | Help, explicit scope dispatch, and root `make ci` validation. |
| `/.gitignore` | Downloaded tools and non-secret caches; subject to [secret-handling rules](security/security.md#secret-handling-boundary). |
| `/pyproject.toml` | Python helper package metadata, Ruff and Pyright configuration. |
| [`/requirements.txt`](../requirements.txt), [`/python.mk`](../python.mk) | Workstation pip pins and shared interpreter paths. |
| `/ci/`, `/docker-bake.hcl`, `/.github/workflows/ci.yml` | Container-based validation; [CI instructions](../ci/README.md). |
| `/docs/` | Documents listed above. |
| `/docs/installation/` | Index and numbered first-install guides. |
| [`/secrets/Makefile`](../secrets/Makefile) | Validate the public inventory offline, check live OpenBao metadata and seed missing entries. |
| [`/secrets/manifest.json`](../secrets/manifest.json) | Wrapped record identifiers, root generations and relative filenames. |
| [`/secrets/openbao/`](../secrets/openbao/) | <a name="write-an-openbao-declaration"></a>One [public declaration](../secrets/README.md#write-an-openbao-declaration) per secret at `<mount>/<path>.yaml`. |
| `/tools/homelab-hsm/` | `homelab-hsm` code submodule: shared Python library/CLI, dependency pins, bundles, and tests. |
| `/secrets/wrapped/` | Private `homelab-secrets` Git submodule containing authenticated encrypted records only; [storage policy](security/encrypted-record-storage.md). |
| `/clusters/{trust,backup,pi,metal}/` | Independent cluster configuration and operational pins. |
| `/make/` | Shared Make implementation, without global cluster-version defaults. |
| `/scripts/` | Python helpers and small Bash scripts. |
| `/charts/` | Repository-owned Helm source where useful. |
| `/tofu/modules/` | Reusable modules; live roots/state stay with their scopes. |
| `/support/ups/` | Shutdown-coordinator management and Trust bootstrap KMS configuration. |
| `/support/hsm/` | Debian and Ubuntu prerequisites, optional Trust KMS rehearsals and probes. |
| `/runbooks/` | Reusable supporting-host setup, ongoing operation, maintenance, and recovery procedures. |

## Common cluster layout

Every cluster follows this contract; optional directories appear only where needed.

| Path under `/clusters/<cluster>/` | Contents |
| --- | --- |
| `README.md` | Purpose, operational entry points, and links to architecture, inventory, and runbooks. |
| `Makefile` | Fixed cluster identity; shared rules loaded through absolute repository paths. |
| `toolchain.toml` | CLI download sources and reviewed checksums; release pins stay in `versions.yaml`. |
| `bin/` | Ignored, reproducible tools and generated launchers. |
| `versions.yaml` | Talos, Kubernetes, extensions/images; [schema TBD][conventions-work]. |
| `cluster.yaml` | Optional only where needed for non-secret settings not expressed through native Talos patches. |
| `nodes/` | Optional per-node metadata not already expressed by native Talos patches; Trust uses no custom node schema. |
| `talos/patches/` | Authoritative, native Talos cluster, role and node configuration documents. |
| `talos/rendered/` | Committed, deterministic, non-secret per-node patch bundles. CI checks exact regeneration. |
| `talos/image/` | Image Factory schematics or equivalent definitions/extensions. |
| `network/` | Interface assignments and network settings. |
| `storage/piraeus/` | Pool assignments, replica placement, StorageClasses where applicable. |
| `storage/manual/` | Manual-pool ownership/use records; no automatic creation or destruction. |
| `helm/releases.yaml` | Chart sources, exact versions, namespaces, values paths. |
| `helm/values/{infrastructure,workloads}/` | Cluster-owned release values. |
| `manifests/` | Resources outside Helm releases; secret references only. |
| `openbao/consumers.json` | [Reader grants](../secrets/README.md#openbao-consumer-inventory) owned by the consuming cluster. |
| `tofu/` | Independent OpenTofu root/state boundary; split further only for distinct lifecycles. |
| `tofu/backend.tf` | Local state backend and encryption settings. The OpenTofu wrapper supplies the state file path. |
| `tofu/.terraform.lock.hcl` | Committed provider lock. |

Trust and Backup use the same Talos renderer. Each bundle can include one
`version: v1alpha1` base document for cluster settings such as the
[admin kubeconfig lifetime](security/security.md#kubernetes-admin-certificates).
Other documents have distinct `apiVersion`, `kind` and optional `name` identities.
Edit native patches, run
`make render`, and commit the regenerated bundle with its sources.
`make check-rendered` detects stale bundles. Each node's committed bundle is
the sole public patch input for generating its full machine configuration
with recovered credentials in memory, then validating and applying it.
For installed nodes, [Trust](../runbooks/trust.md#reconcile-the-running-talos-configuration)
and [Backup](../runbooks/backup.md#reconcile-the-running-talos-configuration)
use `config-preview` and `config-apply`. Both call the [shared reconciliation
helper](../scripts/homelab/talos/reconcile.py) after recovering the cluster's
identity and generating its full configuration.

Keep machine-readable node assignments synchronized with the inventory. A declaration does not authorize disk initialization.

Plaintext secret-bearing kubeconfigs, talosconfigs, machine secrets, **complete secret-bearing rendered configurations**, tokens, and keys have no workstation-disk location. Public committed per-node patch bundles under `talos/rendered/` contain non-secret configuration only and must never include credentials. Wrapped credential records are permitted in `/secrets/wrapped/`. Trust uses sealed anonymous memory descriptors for offline configuration generation and verified tmpfs directories for native client signing; [other runtime storage][conventions-work] remains TBD under [security.md](security/security.md#secret-handling-boundary).

The shared [OpenTofu runner](../scripts/tofu.py) stages each
[root's inputs](../scripts/tofu_roots.py) in memory and uses the
[scoped key helper](../scripts/tofu_key.py) for state and plan encryption.
The [shared chart pins](../clusters/common/helm/pins/) cover LocalPV,
MetalLB, External Secrets Operator, Headlamp, cert-manager and Metrics Server.
Each infrastructure root owns its local cert-manager installation. Only
Trust stages the ACME issuer chart. Its [DNS token helper](../runbooks/trust-cert-manager.md#deliver-the-dns-token)
manages the Cloudflare Secret separately from OpenTofu.
Trust manages ESO and its CRDs alongside OpenBao in its workload root.
All other clusters use their infrastructure root for ESO and its CRDs.
Each cluster owns its Helm values and local charts.

For Headlamp, put `  - ${headlamp_viewer}` on its own line in the cluster's
`extraManifests` list, as in [Trust's values](../clusters/trust/helm/values/workloads/headlamp.yaml).
The OpenTofu runner inserts the [viewer account and permissions](../clusters/common/helm/values/headlamp-viewer.yaml)
there and prefixes the RBAC resource names with the cluster name. This keeps
the viewer and cluster-specific resources in one list. The chart receives
the staged values file. [Backup's values](../clusters/backup/helm/values/workloads/headlamp.yaml)
add the ExternalSecret and configure Traefik TLS termination. Trust mounts
its local certificate in Headlamp.

Trust and Backup keep infrastructure in `tofu/` and workloads in `tofu-workload/`.
All four roots use the single-writer [private state checkout](../runbooks/opentofu.md#prepare-the-state-checkout)
at `../homelab-opentofu-state`.
Each has [its own encrypted state and wrapped key](../runbooks/opentofu.md#choose-the-state-and-key).

| Cluster | Infrastructure | Workloads |
| --- | --- | --- |
| Trust | [ZFS LocalPV, cert-manager, ACME issuers, MetalLB and Metrics Server](../runbooks/opentofu.md#trust-infrastructure) | [OpenBao, ESO, Zot, KMS adapter, Headlamp and certificate publishers](../runbooks/trust-workloads.md#plan-and-apply) |
| Backup | [ZFS LocalPV, MetalLB, Traefik, ESO, internal cert-manager and Metrics Server](../runbooks/opentofu.md#backup-infrastructure) | [Garage, Headlamp and OpenBao readers](installation/03-backup.md#deploy-backup-workloads) |

Trust and Backup share the [OpenTofu Make targets](../clusters/common/tofu.mk).
Use `tofu-*` for infrastructure and `tofu-workload-*` for workloads.
Go straight to the plan for deployment. For development or CI, use
`tofu-validate` or `tofu-workload-validate` to check a root without cluster
access or a state key. The runner symlinks each chart filename in the RAM
workspace to its verified archive in `.cache/helm/`. OpenTofu initializes providers using
`.cache/tofu-providers/<cluster>/`. See [cache cleanup](../runbooks/opentofu.md#local-download-cache).

Make derives the cluster from its directory and passes an explicit
`<cluster>/<root>` scope to all OpenTofu helpers. Each root needs a
[manifest entry](../secrets/manifest.json) for its key and a
[root profile](../scripts/tofu_roots.py) for its charts and any root-specific
inputs. OpenTofu and `kubectl` use the same [cluster client registry](../scripts/cluster_clients.py).
Register each cluster once, independently of its OpenTofu roots. No cluster
is selected by default.

## Shared implementation

| Proposed path | Responsibility |
| --- | --- |
| `/make/common.mk` | Paths, scope checks, help, prerequisites. |
| [`/clusters/common/tools.mk`](../clusters/common/tools.mk) | Install and verify each cluster's pinned Talos and Kubernetes clients. |
| `/make/talos.mk` | Render, bootstrap, operate, upgrade nodes through supported Talos APIs/integrations. |
| `/make/helm.mk` | Render/deploy selected releases. |
| `/clusters/common/tofu.mk` | Operate the selected root/state. |
| `/make/storage.mk` | Validate disks, coordinate assigned Piraeus preparation, inspect manual pools. |
| `/scripts/homelab/` | Application helpers use shared wrapping and token access from `tools/homelab-hsm/homelab_secrets`. They include [OpenBao unseal](../runbooks/trust-openbao-initialize.md#unseal-and-verify), the [Talos KMS adapter](../runbooks/talos-kms-adapter.md) and [Trust bootstrap KMS](../runbooks/main-coordinator.md). |
| `/scripts/bash/` | Small shell helpers. |
| `/charts/<chart>/` | Chart definition, values, templates, dependency locks. |
| `/tofu/modules/<module>/` | Shared definitions without credentials or ownership of other scopes' state. |

Make supplies scope and resolved tools. Helpers must not infer cluster, endpoint, version, or executable from ambient defaults. Use Python for substantial logic and Bash for small tasks. Helpers run on a workstation or suitable runner. Ansible provides base bootstrap for UPS hosts. See the [coordination worklogs](clusters.md#ups-coordination) for service configuration and hardware verification.

Reference upstream charts by version rather than copying them. Package repository-owned charts as immutable versioned artifacts so clusters can adopt changes separately; [artifact source and release orchestration][conventions-work] remain TBD.

## Tool versions and command scopes

Each cluster scope owns `toolchain.toml`, `versions.yaml`, and `bin/`. Cluster pins cover `kubectl`, `talosctl`, `helm`, `tofu`, and required clients/runtimes such as `bao` or Python. Select tools for the operator's OS/architecture, independently of node architecture.

Trust and Backup share the [installer](../clusters/common/tooling.py).
In either cluster, `tools` prepares the admin shell, `talosctl` and `kubectl`.
To verify all three offline, run `make -C clusters/trust check-tools` or
`make -C clusters/backup check-tools check-kubectl`. Backup checks `kubectl`
separately. Both clusters use `tofu-tools` and `tofu-check` for OpenTofu.

The [boot media targets](../clusters/common/boot-media.mk) run the
[Image Factory helper](../clusters/common/schematic.py). Each cluster fixes
its architecture and maintenance ISO schematic. `schematic-id` and
`installer-image` use the operator's `SCHEMATIC`.

Shared [Talos helpers](../scripts/homelab/talos/)
handle wrapping, in-memory configuration, and credential issuance. Each
cluster owns its identity and node configuration. For first enrollment,
Trust and Backup share [`secrets-init`](../clusters/common/talos-secrets.mk).
The [helper](../scripts/talos_secrets_init.py) uses the cluster's pinned
`talosctl` and the record and key ID from its client profile.

A client profile selects the Talos node, Kubernetes API endpoint, wrapped
bootstrap record, key ID and any node check required before fetching a
kubeconfig. [Backup's identity helper](../scripts/backup_identity.py) checks
the enrolled hardware UUID before acquisition and again when delivering a
ZFS key with an existing session.

The [shared Make target](../clusters/common/admin-session.mk) runs the
[launcher](../scripts/admin_session.py) for the selected cluster. The
[Bash and Zsh startup hook](../scripts/admin_session.sh) sets the prompt
and client paths. The [client registry](../scripts/cluster_clients.py)
uses the [session resolver](../scripts/homelab/talos/session.py) to validate
both clients before reuse. See the [admin session policy](security/security.md#interactive-admin-sessions)
for expiry, independent prompts and cleanup.

For a standalone command, `get_talos_client` recovers the
selected identity with the YubiKey and issues a fresh client. Use
`get_kubeconfig` for Kubernetes alone. OpenTofu state keys and the Trust
cert-manager DNS token still require independent recovery.

[Trust](../runbooks/trust.md#smoke-test-the-running-installation) and
[Backup](../runbooks/backup.md#smoke-test-the-running-installation)
share [smoke targets](../clusters/common/smoke.mk). Place checks that can
run after the infrastructure root alone in `smoke-test-infrastructure`.
Checks that require workload resources belong in `smoke-test-workload`.
`smoke-test` runs both in order, even after a failed check, with one result.
Each invocation shares one Talos client and one fresh Kubernetes client
across the selected checks. It discards the kubeconfig on exit.

Trust and Backup include the [shared kubectl target](../clusters/common/kubectl.mk).
Run each example from the repository root in the matching cluster's
admin shell or run both outside a session after installing each scope's tools.

```zsh
make -s -C clusters/trust kubectl KUBECTL_ARGS='get nodes -o wide'
make -s -C clusters/backup kubectl KUBECTL_ARGS='get nodes -o wide'
```

The target checks the selected cluster's pinned talosctl and kubectl and
passes kubectl a sealed in-memory kubeconfig. It reuses the active session
for the same cluster or recovers the identity with the YubiKey outside a session. Use `-s` for pipelines so Make omits its directory banners.
Tool checks and credential prompts go to stderr. Quote arguments as for a
shell command and keep secrets out of `KUBECTL_ARGS`.

The [Headlamp login target](../clusters/common/headlamp.mk) uses the same
client selection. It requests a one-hour token for `headlamp-viewer` in the
`headlamp` namespace and streams it only to a pipe or socket. Use the
[Headlamp runbook](../runbooks/headlamp.md) for both clusters.

Make verifies pins, uses absolute executable paths, and prepends the scope's `bin/` to subprocess `PATH`. Missing/mismatched tools fail or trigger pinned installation; never fall back to global tools. Document/check bootstrap Make and helper-runtime prerequisites.

### Workstation Python

The [root Makefile](../Makefile) sets up all three environments through
[`make workstation-tools`](../README.md#workstation-setup). Use the targets
below to update individual environments.
Only installation needs the network. The public HSM submodule supplies its
verified offline bundle, including the wrapping library and CLIs. Pip installs
PyYAML, boto3 and their additional dependencies from the root requirements.
Both `make python-tools` and `make -C support/hsm kms-rehearsal-tools`
use [the same pip options](../python.mk) for their online packages. They
install only explicitly listed wheels and require a matching SHA-256 hash.
Each explicit setup reinstalls those packages so pip checks the wheel bytes
even when the version already matches. Routine commands do not reinstall.

When updating either requirements file, pin every dependency outside the
HSM bundle with `==`. Download the wheels for CPython 3.13 and 3.14 on
Linux x86-64, compare their SHA-256 hashes with the release files on PyPI
and add one `--hash=sha256:…` per distinct wheel. A single compatible
wheel can cover both versions. Keep the wheels outside the repository.

`make python-check` checks the format of the hash entries, compares the
installed workstation versions with the root and HSM pins and runs
`pip check` offline. It does not rehash installed files.

| Purpose | Default path | Individual setup from the repository root |
| --- | --- | --- |
| Cluster, secret and coordinator administration | `~/.local/share/homelab/venvs/homelab` | `make python-tools` |
| [KMS probes and rehearsals](../support/hsm/README.md#trust-kms-loopback-rehearsal) | `~/.local/share/homelab/venvs/kms-rehearsal` | `make -C support/hsm kms-rehearsal-tools` |
| UPS Ansible | `support/ups/.venv` | `make -C support/ups tools` |

Use distinct absolute paths for `HOMELAB_VENV` and `KMS_VENV` overrides.
Set them consistently for setup and use. Admin sessions export the selected
`HOMELAB_VENV` to nested Make commands. `make python` uses isolated Python
with bytecode writes disabled. Cluster tooling that bootstraps the pinned
clients still runs with `python3`.

[Step 00](installation/00-yubikey-setup.md) uses the standalone imported
HSM checkout directly. It remains independent of the parent requirements.

### Planned command dispatch

These examples are part of the [deployment conventions review][conventions-work].

```sh
make help
make CLUSTER=trust tools
make CLUSTER=trust bootstrap
make -C clusters/trust status
make -C clusters/pi node-bootstrap NODE='<node-id>'
make -C clusters/metal upgrade
```

Root dispatch and direct invocation resolve the same scope. Default to help; mutating targets require one explicit scope, with no default all-cluster mutation. Resolve endpoints/credentials independently of the current Kubernetes context.

CLI, Talos/Kubernetes, and Helm pins each have one authoritative location. Validate compatibility during upgrades; shared helpers must support clusters still using older pins. Catalog changes do not upgrade clusters.

## Provisioning and storage ownership

Aim for unattended, repeatable provisioning once prerequisites, identities, disk assignments, and secret access are established. Validate inputs before mutation and stop on ambiguity.

| Storage category | Boundary |
| --- | --- |
| Assigned Talos OS disks | Automate installation and supported mirror/encryption setup after validation. |
| Assigned Piraeus disks | Automated preparation may use only declared devices; [pool and encryption implementation](../.worklog/todo/1-planned/design-piraeus-storage.md) TBD. |
| Non-Piraeus ZFS data disks | Manual preparation/repair only; no automatic wipe, format, create, replace, or destroy. |
| Other data disks, spares, unknown devices | Excluded until explicitly assigned. |

Use stable disk identities and validate mappings, especially through USB adapters or replacement. Never select by size, apparent emptiness, or `/dev/sdX` alone. Distinguish new provisioning from rebuilds; existing signatures require review, not automatic wiping.

The inventory identifies protected storage: Trust/Backup data mirrors, Metal's non-`piraeus` ZFS pools, old NAS storage, and worker3's separate `ethereum` XFS filesystem.

Manual-pool declarations may drive non-destructive checks/integration. [Metal pool integration](../.worklog/todo/3-deferred/design-metal-manual-storage.md) needs a plan for import, unlock, mounting and volume provisioning; missing/unexpected storage is an error, never grounds to recreate a pool. Destructive maintenance belongs in manual runbooks. Encryption requirements belong in [security.md](security/security.md#disk-encryption-and-opentofu).

## UPS shutdown coordinators

Use `/support/ups/` for Ansible management of all three coordinators.
The [base runbook](../runbooks/ups-coordinator-base-setup.md) covers
Raspberry Pi OS Lite (64-bit) on microSD, bootstrap and hardening.
`ups-aux` serves Trust and Backup and runs the [Trust bootstrap KMS](installation/01-main-coordinator.md).
NUT monitors the shared UPS locally. The [`ups-aux` plan][ups-work] covers
the exporter and shutdown sequencing for Trust and Backup.

| Path under `/support/ups/` | Contents |
| --- | --- |
| `README.md` | Operational entry points and links to mappings/recovery. |
| `Makefile` | Workstation tools, base configuration, UPS monitoring, verification and coordinator KMS operations. |
| `requirements.txt` and `.venv/` | Pinned Ansible dependencies and ignored tools, run with their own interpreter. |
| `install-system-dependencies.sh`, `check-tools.py` | Ubuntu 22.04+ workstation prerequisites and Python 3.13–3.14 runtime/dependency verification. |
| `inventory.yaml`, `ansible.cfg` | Three approved hostnames, `administrator` SSH account, and strict SSH settings. See [first boot and trusted SSH access](../runbooks/ups-coordinator-base-setup.md#first-boot-and-trusted-ssh-access) for address and name resolution setup. |
| `ansible/playbooks/`, `ansible/tasks/`, `ansible/files/` | Single-host bootstrap, sudo policy, verification, Certbot helpers and KMS service. |
| `ansible/roles/` | Base hardening through `coordinator_hardening` and [local UPS monitoring](../runbooks/ups-monitoring.md) through `coordinator_nut`. |
| `ansible/templates/` | Non-secret service templates. |
| `ansible/requirements.yml` | Pinned external roles/collections if selected. |

Ansible installs service code. The [operator helpers](security/encrypted-record-storage.md#coordinator-deployment)
manage credentials independently. OpenTofu has no coordinator role.
Keep hardware and power mappings in the [inventory](inventory.md#shared-infrastructure).

### Power-loss shutdown and manual startup

**Decision:** After UPS-triggered shutdown, systems remain off until the operator powers them on one at a time, even if mains power returns during shutdown.

- Set firmware power restoration to **stay off**; disable Wake-on-LAN and other automatic wake sources where supported. No scheduled or coordinator-driven power-on.
- Record device support, settings, and verification in the inventory. Check Raspberry Pi boards, coordinators, and UPS outlets separately. Document how to isolate devices that cannot stay off.
- Bring Trust services up before dependent clusters. Follow the [startup order and readiness checks](../runbooks/startup.md).
- Manual disk unlock and OpenBao unseal are acceptable under the independent-recovery design.
- This policy permits explicitly requested maintenance reboots and unattended provisioning after deliberate power-on.

Track hardware verification in the [worklog for each coordinator](clusters.md#ups-coordination).

## Central runbooks

Each runbook states scope, prerequisites, secret-source references, expected state, ordered steps, verification, and recovery actions. Link scope-specific inputs rather than copying procedures.

Use the [runbook index](../runbooks/README.md) for an installed system.
Link common steps from the [installation guides](installation/README.md)
at the point of use. Keep design decisions in the owning document and
link each untested procedure to its [worklog](../AGENTS.md#keep-task-worklogs).

## Open decisions

- Talos MD RAID1 [installation](../.worklog/todo/3-deferred/verify-first-install.md) and [boot recovery after disk failure](../.worklog/todo/2-nice-to-have/verify-disk-replacement.md) on each platform.
- [Node and disk schema and inventory synchronization][conventions-work].
- [Helm orchestration, immutable-chart storage and ownership across scripts and OpenTofu][conventions-work].
- Scope-specific architecture questions remain in [clusters.md](clusters.md); security and backup implementation questions remain in their owning documents.

[ups-work]: ../.worklog/doing/design-ups-shutdown.md
[conventions-work]: ../.worklog/todo/2-nice-to-have/settle-deployment-conventions.md
