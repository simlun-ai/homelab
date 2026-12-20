# Repository Layout

**Draft structure and operating conventions.** Proposed paths are repository-relative; they do not establish implementation or deployment.

## Document ownership

| Document | Authoritative content |
| --- | --- |
| [Inventory](inventory.md) | Hardware, node/disk assignments, shared equipment, capacity totals. |
| [Clusters](clusters.md) | Topology, dependencies, services, workload and replica placement. |
| [Network](network.md) | VLANs, addressing, cluster networking, and gateway outage behavior. |
| [Components](components.md) | Software catalog and versions; operational pins remain scope-owned. |
| This document | Directory ownership, tool scopes, provisioning boundaries, operating entry points. |
| [Installation](installation/README.md) | Main implementation TODO list, numbered installation runbooks, and verification progress. |
| [Security](security/security.md) | Core secrets, YubiKeys, custody, workstation handling, encryption. |
| [YubiKey catalogue](security/yubikey.md) | Credential/use-case catalogue, lookup identifiers, challenge construction, unresolved bootstrap coverage. |
| [Security work areas](security/security.md#remaining-decisions) | Topic documents under `docs/security/`, recording approved decisions and remaining TBD work. |
| [Backup and restore](backup-and-restore.md) | Backup design, independent recovery dependencies, restore planning. |
| [Emergency Recovery Guide](emergency-recovery-guide.md) | Standalone, non-secret recovery instructions. |

Keep details in their owning document and link from other documents. The recovery guide must retain enough recovery instructions to work independently.

## Proposed root layout

| Path | Responsibility |
| --- | --- |
| `/README.md` | Brief overview, dependency order, and links to cluster READMEs, docs, and runbooks. |
| `/AGENTS.md` | Repository editing rules. |
| `/.worklog/{todo,doing,done}/` | Queued tasks, active worklogs, and numbered completion records. See the [worklog rules](../AGENTS.md#keep-task-worklogs). |
| `/.archive/YYYY-MM-DD/` | Historical documents, grouped by the date they moved and filed under their original repository paths. |
| `/Makefile` | Help, explicit scope dispatch, and root `make ci` validation. |
| `/.gitignore` | Downloaded tools and non-secret caches; subject to [secret-handling rules](security/security.md#secret-handling-boundary). |
| `/pyproject.toml` | Python helper package metadata, Ruff and Pyright configuration. |
| [`/requirements.txt`](../requirements.txt), [`/python.mk`](../python.mk) | Workstation pip pins and shared interpreter paths. |
| `/ci/`, `/docker-bake.hcl`, `/.github/workflows/ci.yml` | Container-based validation; [CI instructions](../ci/README.md). |
| `/docs/` | Documents listed above. |
| `/docs/installation/` | Installation plan and `NN-<headline>.md` runbooks; grow implementation as each step is tried. |
| [`/secrets/Makefile`](../secrets/Makefile) | Browse and validate the [public secret inventory](#public-secret-inventory) offline, check live OpenBao metadata and seed missing entries. |
| `/secrets/manifest.json` | Public catalogue of directly wrapped records. Contains only key identifiers, wrapping root names and relative filenames. |
| [`/secrets/openbao/`](../secrets/openbao/) | Public OpenBao declarations. Each `<mount>/<path>.yaml` describes provisioning, recovery and consumer files without storing secret values. |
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
| `versions.yaml` | Talos, Kubernetes, extensions/images; schema TBD. |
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
For installed nodes, [Trust](installation/02-trust.md#reconcile-the-running-talos-configuration)
and [Backup](installation/03-backup.md#reconcile-the-running-talos-configuration)
use `config-preview` and `config-apply`. Both call the [shared reconciliation
helper](../scripts/homelab/talos/reconcile.py) after recovering the cluster's
identity and generating its full configuration.

Keep machine-readable node assignments synchronized with the inventory. A declaration does not authorize disk initialization.

Plaintext secret-bearing kubeconfigs, talosconfigs, machine secrets, **complete secret-bearing rendered configurations**, tokens, and keys have no workstation-disk location. Public committed per-node patch bundles under `talos/rendered/` contain non-secret configuration only and must never include credentials. Wrapped credential records are permitted in `/secrets/wrapped/`. Trust uses sealed anonymous memory descriptors for offline configuration generation and verified tmpfs directories for native client signing; other runtime storage remains TBD under [security.md](security/security.md#secret-handling-boundary).

The shared [OpenTofu runner](../scripts/tofu.py) stages each
[root's inputs](../scripts/tofu_roots.py) in memory and uses the
[scoped key helper](../scripts/tofu_key.py) for state and plan encryption.
The [shared chart pins](../clusters/common/helm/pins/) cover LocalPV,
MetalLB, External Secrets Operator, Headlamp, cert-manager and Metrics Server.
Each infrastructure root owns its local cert-manager installation. Only
Trust stages the ACME issuer chart and recovers the Cloudflare DNS token.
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

Trust uses `clusters/trust/tofu/` for LocalPV, StorageClasses, cert-manager,
the shared ACME issuers, MetalLB, and Metrics Server. Its encrypted state is held in the separate single-writer checkout `../homelab-opentofu-state`.
The [OpenBao workload](installation/trust-openbao.md) uses
`clusters/trust/tofu-workload/` and its own encrypted
`trust-workload.tfstate` in that checkout. Its Certificate uses the
production ClusterIssuer and its Service requests the reserved MetalLB
address. The wider workload deployment policy remains open.
See [Trust OpenTofu bootstrap](../runbooks/trust-opentofu-bootstrap.md).
Backup uses the same infrastructure workflow in `clusters/backup/tofu/`
for LocalPV, its StorageClass, MetalLB, Traefik, ESO,
[internal cert-manager](installation/03-backup.md#install-and-verify-backup-cert-manager)
and [Metrics Server](installation/03-backup.md#install-and-verify-backup-metrics-server).
It writes `backup-infrastructure.tfstate`
in the same private checkout using a separate wrapped key. [Backup LocalPV installation](installation/03-backup.md#install-and-verify-backup-zfs-localpv)

Backup's [workload root](../clusters/backup/tofu-workload/) uses
`backup-workload.tfstate` in the same checkout with its own wrapped key.
Trust and Backup share the [OpenTofu Make targets](../clusters/common/tofu.mk).
Use `tofu-*` for infrastructure and `tofu-workload-*` for workloads.
Make derives the cluster from its directory and passes an explicit
`<cluster>/<root>` scope to all OpenTofu helpers. Each root needs a
[manifest entry](../secrets/manifest.json) for its key and a
[root profile](../scripts/tofu_roots.py) for its charts and any root-specific
inputs. OpenTofu and `kubectl` use the same [cluster client registry](../scripts/cluster_clients.py).
Register each cluster once, independently of its OpenTofu roots. No cluster
is selected by default.
[Backup workload setup](installation/03-backup.md#prepare-the-backup-workload-root)

### Public secret inventory

From the repository root, initialize the public code submodule and install
the shared Python environment. The tools target also installs `htpasswd`
from `apache2-utils` on Debian or Ubuntu if missing. Only `seed` requires it.

```sh
git submodule update --init --recursive -- tools/homelab-hsm
make -C secrets tools
```

Use `list` to see which store owns each entry and how to provision and
recover it. Add `VERBOSE=1` to see each OpenBao description and the
repository files listed in `usedBy`. The [wrapped manifest](../secrets/manifest.json)
has no descriptions or consumer lists, so its rows stay compact.

```sh
make -C secrets list
make -C secrets list VERBOSE=1
make -C secrets validate
```

Both views validate the whole inventory before printing any rows. Use
`validate` after edits when you only need a pass count or a diagnostic.
The [loader](../scripts/homelab/secret_inventory.py) checks wrapped record
identifiers and filenames, declaration paths, provisioning and recovery
methods, derivation dependencies, ownership, reader grants and both
directions of the links described below.
It runs offline without a YubiKey or the private records checkout.
It cannot establish whether a secret exists in either store.

The [OpenBao declarations](../secrets/openbao/) mirror the `workload-kv`
and `transit` mounts. For example, [Garage TLS](../secrets/openbao/workload-kv/backup/garage/tls.yaml)
describes `workload-kv/backup/garage/tls`. Its `usedBy` list points to
the [publisher helper](../scripts/trust_certificates.py), reader grant,
delivery template and [Ingress](../clusters/backup/helm/charts/garage/templates/ingress.yaml)
that consumes the synced Secret. For each [certificate declaration](installation/trust-cert-manager.md#publish-the-garage-certificate),
the loader derives the publisher name and KV key from the path. The OpenTofu
runner stages `certificate-publishers.generated.json` in the temporary Trust
workload directory with just the DNS names and mount-relative keys.

Each cluster in [Trust's Talos KMS registry](../clusters/trust/tofu-workload/talos-kms.json)
must set `declaredIn` to `secrets/openbao/transit/talos-<cluster>.yaml`.
Each such declaration must list the registry in `usedBy`. The registry
keeps deployment details such as the adapter image, hostname and nodes.
The [Backup key declaration](../secrets/openbao/transit/talos-backup.yaml)
records the key type and the versions needed to unlock existing disks.
For Transit, `recovery.requiredVersions` must be a nonempty list of
distinct positive integers. The loader requires a [manifest reservation](security/yubikey.md#transit-recovery-checks)
for each registered key and required version. The [restore helper](../scripts/trust_openbao_restore.py)
uses the saved test ciphertexts to verify the restored keys.
The [Trust KMS helper](../scripts/trust_openbao_kms.py) uses the validated
declaration for [first enrollment](installation/trust-talos-kms.md#first-enrollment-only),
[adapter access](installation/trust-talos-kms.md#configure-adapter-access)
and [recovery checks](installation/trust-talos-kms.md#preserve-transit-recovery-checks).
Only `openbao-kms-create` can create the key. Neither `openbao-kms-auth`
nor inventory seeding writes to Transit.

Trust's workload bootstrap uses the same inventory to build publisher
grants and the [check and seed policies](installation/trust-workload-secrets.md#inventory-policies).
The [central commands](../scripts/openbao_secrets.py) use those declarations
to [check live metadata and seed missing entries](installation/trust-workload-secrets.md#check-and-seed).
The [shared inventory helper](../scripts/homelab/openbao_inventory.py)
renders policies, checks KV and Transit metadata and creates generated
and derived KV entries through the [HTTPS client](../scripts/homelab/openbao.py).
The [Trust credential commands](../scripts/trust_openbao_credentials.py)
stream the [Zot publisher password](installation/trust-zot.md#publish-the-first-image)
or an [OpenBao UI token](installation/trust-openbao-network.md#sign-in-to-the-web-ui)
to a pipe. They share [YubiKey authorization](../scripts/trust_openbao.py)
with the central commands. The publisher uses the password declaration
to validate the value. UI access remains independent of the inventory.

Give each secret one owner. For a [wrapped identifier](security/yubikey.md#identifier-and-challenge-format),
the validator checks for a verbatim match in KV, then removes
`homelab/v1/` and the final `/rN` generation. It rejects the same path
in OpenBao, with or without the `workload-kv/` prefix.
A wrapped `<scope>/transit/<key>` also conflicts with the
mount-wide `transit/<key>`. This compares names only. It cannot detect
identical values stored under unrelated names.

#### Write an OpenBao declaration

Put one public YAML file under `secrets/openbao/` per logical secret.
Removing that prefix and the `.yaml` suffix gives the OpenBao path.
For KV, use `workload-kv/<cluster>/<path>.yaml`. The client adds the
KV v2 API segments `data` and `metadata`. Keep values, verifiers and
tokens out of these files.

Use exactly four top-level fields. Give the entry a nonempty `description`,
choose the matching `provision` and `recovery` mappings below and [link
its consumers](#link-consumers-to-declarations) in a nonempty `usedBy`
list. The loader rejects duplicate keys, explicit YAML tags and extra fields.

| `provision.method` | Other fields in `provision` | `recovery.method` | Example |
| --- | --- | --- | --- |
| `generate` | `bytes` (positive count of random bytes) and `format` (unpadded `base64url` or lowercase `hex`) | `snapshot` | [Zot password](../secrets/openbao/workload-kv/trust/zot/publisher-password.yaml) |
| `derive` | `algorithm: htpasswd-bcrypt`, `source`, `username` and integer `cost` from 4 to 17 | `rederive` | [Zot verifier](../secrets/openbao/workload-kv/trust/zot/publisher-verifier.yaml) |
| `certificate` | `issuer: letsencrypt-production` and a list of distinct `dnsNames` | `reissue` | [Garage TLS](../secrets/openbao/workload-kv/backup/garage/tls.yaml) |
| `transit` | `type: aes256-gcm96` | `snapshot` with `recovery.requiredVersions` | [Backup KMS](../secrets/openbao/transit/talos-backup.yaml) |

For a derived verifier, set `source` to the generated password's path
relative to the mount, for example `trust/zot/publisher-password`.
The source declaration must list the verifier file in `usedBy`. Put
the reverse comment immediately above `source`. The encoded password
must fit bcrypt's 72-byte limit, so use at most 54 random bytes for
`base64url` or 36 for `hex`. Consumers select the KV property `value`
for a generated password and `htpasswd` for the verifier.

Run `make -C secrets validate` and `make -C secrets list VERBOSE=1`.
Review the [inventory policies](installation/trust-workload-secrets.md#inventory-policies)
and the workload's reader grants before provisioning. Changing a
declaration alone cannot [rotate an existing password](installation/trust-workload-secrets.md#rotate-workload-credentials).

#### Link consumers to declarations

List each file that uses the secret once in `usedBy`, relative to the
repository root. Include the current producer configuration and any
declaration that derives a value from the secret. In the consumer, put
a standalone comment immediately above each use, as in the
[Garage ExternalSecret](../clusters/backup/helm/charts/garage/templates/tls.yaml).

```yaml
# OpenBao declaration: secrets/openbao/workload-kv/backup/garage/tls.yaml
key: backup/garage/tls
```

In JSON, add `declaredIn` alongside the reference. The [validator](../scripts/homelab/secret_references.py)
scans public Python, shell, Terraform, Helm, YAML and JSON sources under
`clusters/`, `scripts/` and `support/`, plus the declarations themselves.
It checks file-level links, including references missing from `usedBy`.
It cannot infer an unmarked use in arbitrary code. OpenTofu staging
removes the reserved comment lines from Helm YAML and templates and
omits `declaredIn` from KMS values so the links leave release inputs unchanged.
Trust also removes these lines before sending bootstrap policies to OpenBao.

### OpenBao consumer inventory

Each consuming cluster owns `clusters/<cluster>/openbao/consumers.json`.
[Backup's inventory](../clusters/backup/openbao/consumers.json) sits beside
its public JWT issuer record. The [shared loader](../scripts/homelab/openbao_consumers.py)
takes the cluster name from the directory. Each entry supplies a namespace,
a cluster-unique name and a nonempty `read` list. Pair each literal KV
path under the cluster's prefix with its exact declaration.

```json
{
  "path": "backup/garage/tls",
  "declaredIn": "secrets/openbao/workload-kv/backup/garage/tls.yaml"
}
```

Only `path` determines the read grant. The loader rejects mismatched
links. Neither `declaredIn` nor `usedBy` grants access. Keep secret
values out of the inventory.

The name identifies both the OpenBao role and namespaced SecretStore.
The service account adds `-reader` to that name. The JWT mount is
`<cluster>-eso`, and the policy and audience are `<cluster>-eso-<name>`.
The [shared reader chart](../clusters/common/helm/charts/openbao-readers/)
groups readers in one release per namespace. Each reader gets a service
account, scoped token request permissions and a JWT-backed SecretStore.
The workload root declares
[namespaces separately](../clusters/backup/tofu-workload/namespaces.tf)
so removing the last grant leaves the workload namespace in place.
The workload owns its ExternalSecret and how it maps fields into the
destination Secret. Certificate publication grants no implicit read access.

## Shared implementation

| Proposed path | Responsibility |
| --- | --- |
| `/make/common.mk` | Paths, scope checks, help, prerequisites. |
| `/make/tools.mk` | Install/verify scope pins. |
| `/make/talos.mk` | Render, bootstrap, operate, upgrade nodes through supported Talos APIs/integrations. |
| `/make/helm.mk` | Render/deploy selected releases. |
| `/clusters/common/tofu.mk` | Operate the selected root/state. |
| `/make/storage.mk` | Validate disks, coordinate assigned Piraeus preparation, inspect manual pools. |
| `/scripts/homelab/` | Application consumers; shared wrapping/token access is imported from `tools/homelab-hsm/homelab_secrets`. Workstation unseal and the [Talos KMS adapter](security/security.md#talos-kms-adapter) remain planned. The [Trust KMS envelope/session core](security/trust-bootstrap-kms.md#implemented-software-core-and-its-limits) is implemented under `scripts/homelab/trust_kms/`; its daemon and deployment remain planned. |
| `/scripts/bash/` | Small shell helpers. |
| `/charts/<chart>/` | Chart definition, values, templates, dependency locks. |
| `/tofu/modules/<module>/` | Shared definitions without credentials or ownership of other scopes' state. |

Make supplies scope and resolved tools; helpers must not infer cluster, endpoint, version, or executable from ambient defaults. Use Python for substantial logic and Bash for small tasks. Helpers run on a workstation or suitable runner; Ansible base bootstrap is implemented for UPS hosts; service configuration and hardware verification remain pending.

Reference upstream charts by version rather than copying them. Package repository-owned charts as immutable versioned artifacts so clusters can adopt changes separately; artifact source and release orchestration remain TBD.

## Tool versions and command scopes

Each cluster scope owns `toolchain.toml`, `versions.yaml`, and `bin/`. Cluster pins cover `kubectl`, `talosctl`, `helm`, `tofu`, and required clients/runtimes such as `bao` or Python. Select tools for the operator's OS/architecture, independently of node architecture.

Trust and Backup use [shared cluster tooling](../clusters/common/) for CLI
acquisition and Image Factory schematics. Their Makefiles select the scope and
installer architecture. Shared [Talos helpers](../scripts/homelab/talos/)
handle wrapping, in-memory configuration, and credential issuance. Each
cluster owns its identity, node configuration, and install commands.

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

[Trust](installation/02-trust.md#smoke-test-the-running-installation) and
[Backup](installation/03-backup.md#smoke-test-the-running-installation)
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
`headlamp` namespace and streams it only to a pipe or socket. Follow the
[Trust](installation/trust-headlamp.md#deploy-and-verify) or
[Backup](installation/03-backup.md#verify-the-backup-headlamp-certificate-and-login)
login procedure for the target cluster.
Backup includes the target for its planned deployment. It needs the viewer
account before it can issue a token.

Make verifies pins, uses absolute executable paths, and prepends the scope's `bin/` to subprocess `PATH`. Missing/mismatched tools fail or trigger pinned installation; never fall back to global tools. Document/check bootstrap Make and helper-runtime prerequisites.

### Workstation Python

The [root Makefile](../Makefile) owns the [operator setup](../README.md#workstation-python).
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

| Purpose | Default path | Setup from the repository root |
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
| Assigned Piraeus disks | Automated preparation may use only declared devices; pool/encryption implementation TBD. |
| Non-Piraeus ZFS data disks | Manual preparation/repair only; no automatic wipe, format, create, replace, or destroy. |
| Other data disks, spares, unknown devices | Excluded until explicitly assigned. |

Use stable disk identities and validate mappings, especially through USB adapters or replacement. Never select by size, apparent emptiness, or `/dev/sdX` alone. Distinguish new provisioning from rebuilds; existing signatures require review, not automatic wiping.

The inventory identifies protected storage: Trust/Backup data mirrors, Metal's non-`piraeus` ZFS pools, old NAS storage, and worker3's separate `ethereum` XFS filesystem.

Manual-pool declarations may drive non-destructive checks/integration. Import, unlock, mounting, or volume provisioning need separately defined automation; missing/unexpected storage is an error, never grounds to recreate a pool. Destructive maintenance belongs in manual runbooks. Encryption requirements belong in [security.md](security/security.md#disk-encryption-and-opentofu).

## UPS shutdown coordinators

Use one `/support/ups/` scope for Ansible provisioning and ongoing management of all UPS coordinators. Base bootstrap, hardening, and verification are implemented; KMS, NUT, and exporters remain pending. `ups-aux` serves both Trust and Backup. Hardware, power supplies, and UPS mappings belong in the inventory.

| Path under `/support/ups/` | Contents |
| --- | --- |
| `README.md` | Operational entry points and links to mappings/recovery. |
| `Makefile` | Implemented local tools/inventory/syntax targets and single-host bootstrap/hardening/verification. |
| `requirements.txt` and `.venv/` | Pinned Ansible dependencies and ignored tools, run with their own interpreter. |
| `install-system-dependencies.sh`, `check-tools.py` | Ubuntu 22.04+ workstation prerequisites and Python 3.13–3.14 runtime/dependency verification. |
| `inventory.yaml`, `ansible.cfg` | Three approved hostnames, `administrator` SSH account, and strict SSH settings. See [first boot and trusted SSH access](../runbooks/ups-coordinator-base-setup.md#3-first-boot-and-trusted-ssh-access) for address and name resolution setup. |
| `ansible/playbooks/`, `ansible/tasks/`, `ansible/files/` | Implemented single-host bootstrap, sudo policy, and verification. |
| `ansible/roles/` | Implemented `coordinator_hardening`; shutdown-manager/service roles remain planned. |
| `ansible/templates/` | Non-secret service templates. |
| `ansible/requirements.yml` | Pinned external roles/collections if selected. |

Raspberry Pi OS Lite (64-bit) on microSD is selected. The shared [base setup runbook](../runbooks/ups-coordinator-base-setup.md) covers image preparation from a Linux workstation and Ansible bootstrap for all three coordinators. [01 - Main coordinator](installation/01-main-coordinator.md) adds Trust's bootstrap KMS services. The Trust/Backup coordinator also hosts the planned [Trust bootstrap KMS](security/security.md#trust-bootstrap-kms); keep its non-secret configuration in this supporting-host scope. Deploy its [wrapped credentials](security/encrypted-record-storage.md#coordinator-deployment) to local persistent storage; Ansible copies ciphertext without decrypting it. OpenTofu has no assigned coordinator role. NUT and Prometheus exporter setup will be added to the shared runbook later; shutdown credentials, triggers, and sequencing remain TBD; apply the [secret-handling policy](security/security.md#secret-handling-boundary).

### Power-loss shutdown and manual startup

**Decision:** After UPS-triggered shutdown, systems remain off until the operator powers them on one at a time, even if mains power returns during shutdown.

- Set firmware power restoration to **stay off**; disable Wake-on-LAN and other automatic wake sources where supported. No scheduled or coordinator-driven power-on.
- Record device support, settings, and verification in the inventory. Check Raspberry Pi boards, coordinators, and UPS outlets separately; unsupported behavior/manual power isolation remain TBD.
- Bring Trust services up before dependent clusters. Exact node order/readiness checks belong in the startup runbook.
- Manual disk unlock and OpenBao unseal are acceptable under the independent-recovery design.
- This policy permits explicitly requested maintenance reboots and unattended provisioning after deliberate power-on.

These are intended settings, not verified hardware behavior.

## Central runbooks

Each runbook states scope, prerequisites, secret-source references, expected state, ordered steps, verification, and recovery actions. Link scope-specific inputs rather than copying procedures.

Numbered installation procedures and their implementation progress belong in [docs/installation/](installation/README.md), beginning with YubiKeys, the main coordinator, and Trust. Add dependent-cluster installation steps there as work progresses. Shared supporting-host setup lives in `/runbooks/` and is linked from numbered installation steps. The operating runbooks below should reuse those procedures where applicable.

| Proposed path under `/runbooks/` | Procedure |
| --- | --- |
| `README.md` | Index/conventions. |
| [`ups-coordinator-base-setup.md`](../runbooks/ups-coordinator-base-setup.md) | Shared OS installation and implemented Ansible base bootstrap; hardware verification pending. |
| `bootstrap-node.md` | Add/rebuild without touching protected data. |
| `upgrade-cluster.md` | Upgrade tools/components, verify health, record recovery options. |
| `prepare-manual-zfs-pool.md` | Identify/prepare encrypted manual storage. |
| `replace-zfs-mirror-member.md` | Replace deliberately; verify resilvering. |
| `replace-md-raid1-os-disk.md` | Replace OS member; restore bootability and verify. |
| `recover-piraeus-volume.md` | Recover replicas/placement after failure or maintenance. |
| `recover-encryption-access.md` | Recover/rotate unlock access under [security.md](security/security.md). |
| `unseal-openbao.md` | Workstation/YubiKey unseal with memory-only secret handling. |
| `operate-talos-kms.md` | Deploy/verify the adapter, rotate transit keys, and recover dependent-node unlock. |
| `operate-trust-bootstrap-kms.md` | Operate/recover the coordinator KMS, touch-authorized sessions, DNS-01 renewal, time readiness, and network hardening; initial setup belongs in [01 - Main coordinator](installation/01-main-coordinator.md). |
| [Trust OpenBao backup operations](installation/trust-openbao-backup-operations.md) | Configure separate backup and restore schedules and inspect the rehearsal release. |
| `ups-shutdown-and-startup.md` | Verify shutdown, stay-off behavior, manual dependency-ordered startup. |

## Open decisions

- Talos MD RAID1 installation and boot recovery on each platform.
- Node/disk schema and inventory synchronization.
- Helm orchestration, immutable-chart storage, and scripts/OpenTofu division.
- Scope-specific architecture questions remain in [clusters.md](clusters.md); security and backup implementation questions remain in their owning documents.
