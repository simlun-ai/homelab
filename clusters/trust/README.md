# Trust cluster

Independent foundational Kubernetes cluster, initially a single control-plane
node (`trust-cp1`, `10.10.0.10`). See the
[installation roadmap](../../docs/installation/02-trust.md).

## Scoped tools and validation

Requires Linux amd64 or arm64, GNU Make, Python 3.13–3.14, CA certificates,
and HTTPS access to GitHub releases and `dl.k8s.io` for initial acquisition.
Tools follow the **operator** architecture, independently of the Pi node.

```sh
make -C clusters/trust tools
make -C clusters/trust validate
```

`versions.yaml` owns release pins; `toolchain.toml` owns official download URL
patterns and reviewed SHA-256 values. The TOML format uses Python's standard
library, without a bootstrap package installation. When upgrading, deliberately
update pins and corresponding upstream hashes together; nothing selects latest
releases automatically. talosctl follows the Talos pin; kubectl follows its own pin.

`tools` verifies existing binaries and replaces missing or changed ones using
an atomic, checksum-verified download into ignored `bin/`. A failed download
leaves any previous binary untouched. A source-URL receipt prevents reusing an
old cached release after a pin change. `check-tools` verifies offline; it never
falls back to host binaries. `validate` requires verified tools and a fresh
public render, then runs native `talosctl validate --mode metal --strict`.
Both clients are hash-checked; no per-helper CLI version probing is required.
Tool acquisition prints flushed progress messages to stderr before cache checks,
downloads, checksum verification, installation and cleanup. Cache misses explain
why a download is needed; network failures identify the tool and source URL.

CI acquires tools in a preparation stage and runs the same validation without
network access. This target validates the public documents with disposable credentials. The
CI native checks also validate the full install config with disposable inputs.
The real install config and physical disk/network checks are separate steps.

## Native Talos patches and committed public render

Source fragments live in `talos/patches/`: cluster-wide documents, optional
control-plane documents, and `nodes/trust-cp1/`. Each file owns **one distinct
native Talos configuration document**. Most use `apiVersion`, `kind` and an
optional `name`. The [admin kubeconfig patch](talos/patches/cluster/admin-kubeconfig.yaml)
uses the single `version: v1alpha1` base document for cluster settings.
Talos merges these documents during generation.

```sh
make -C clusters/trust render
make -C clusters/trust check-rendered
```

Commit the regenerated `talos/rendered/trust-cp1.yaml` with its source patch
edits. CI byte-compares the regenerated output and rejects duplicate document
identities and common secret-bearing fields. This is a defense-in-depth guard,
not a substitute for reviewing content before committing it.

The public render includes the OS mirror and install disk selectors.
Talos-generated defaults, PKI, secrets, early boot arguments and the private
KMS key stay outside the bundle. `install-config-validate` combines the bundle
with the pinned installer image and existing Trust identity in memory.
Keep the resulting configuration off workstation disk.

## Talos bootstrap identity

This repository already has a wrapped Trust identity. Recover it for
ordinary installs, repairs and administration. If deliberately enrolling
a new identity, install the scoped clients and [workstation Python](../../README.md#workstation-python), then
initialize the private wrapped-record submodule first. From the checkout
root, run the following command.

```sh
venv="${HOMELAB_VENV:-$HOME/.local/share/homelab/venvs/homelab}"
"$venv/bin/python" -I -B scripts/trust_talos_secrets.py init \
  --talosctl "$PWD/clusters/trust/bin/talosctl" --wrap "$venv/bin/homelab-wrap"
```

The helper creates `secrets/wrapped/trust-talos-bootstrap.json` exclusively.
Record its public identifier in the manifest when adding a new record,
publish only the ciphertext in the private submodule, then pin its commit
in the parent. The `recover` action takes `--unwrap` and requires a
protected downstream pipe. Use the Make targets for routine recovery.

## Administration client inspection

```sh
make -C clusters/trust admin-inspect
```

The helper recovers the existing Talos authority and locally inspects a
fresh eight-hour client. The `trust` context uses the single IPv4 address in
the committed node LinkConfig as both endpoint and target node. Output
contains only the context, endpoint, node, roles, and certificate dates.
The signed client stays in protected memory. Use `kubectl` for
authenticated Kubernetes operations. Use `config-preview` and `config-apply`
to [reconcile the running Talos configuration](../../docs/installation/02-trust.md#reconcile-the-running-talos-configuration).

## Install and recover Trust

Use the [Trust install runbook](../../docs/installation/02-trust.md#trust-pi-rebuild-checklist)
for boot media, validation, installation, and verification. Use the
[experiment archive](../../docs/experiments/trust/README.md) for dated
discovery and rehearsal results.

## OpenTofu infrastructure

The [Trust OpenTofu bootstrap runbook](../../runbooks/trust-opentofu-bootstrap.md)
covers key enrollment, encrypted state in the private sibling checkout,
and LocalPV installation. See the [cert-manager runbook](../../docs/installation/trust-cert-manager.md)
for the wrapped Cloudflare token and staging verification. Use the scoped `tofu-tools`, `tofu-validate`,
`tofu-plan`, and `tofu-apply` Make targets.
