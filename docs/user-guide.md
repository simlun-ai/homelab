# Homelab user guide

Connect to the homelab network and use its [local DNS](network.md). Open
Headlamp and OpenBao in a browser. Use a container client for Zot and an
S3 client for Garage.

Run commands from the repository root on a [prepared workstation](../README.md#workstation-setup)
with the private records and a YubiKey.

For browser sign-in, disable clipboard history first. Run the service's
token command in a regular terminal or the matching cluster's admin shell.
Touch the YubiKey when prompted. `pbcopy` copies the one-hour token to your
clipboard. Paste it into the intended sign-in page and clear the clipboard.

## Command-line access

An [admin session](security/security.md#interactive-admin-sessions) gives
you **full administrator access** to Kubernetes and Talos for eight hours.
For read-only access, use Headlamp on [Trust](#trust) or [Backup](#backup).

Run the command for your cluster in a regular terminal. Use separate
terminals if you need both clusters.

**Trust**

```zsh
make -C clusters/trust admin-session
```

**Backup**

```zsh
make -C clusters/backup admin-session
```

Touch the YubiKey once. The new shell configures `kubectl` and `talosctl`
for the selected cluster. The prompt shows the cluster and time remaining,
for example `[trust,7h59m]`.

```zsh
kubectl get nodes
kubectl get pods -A
kubectl top nodes
talosctl version
```

Check that `kubectl get nodes` shows `trust-cp1` or `backup-cp1` as expected
before making changes. Type `exit` to close the shell and remove its
temporary credentials. If the prompt shows `expired`, exit and start a
fresh session.

## Trust

| Service | What you can do | Access |
| --- | --- | --- |
| [Headlamp](https://headlamp-trust.k8s-aux.simlun.se/c/trust/nodes) | View Trust workloads, node health, CPU and memory usage | [Viewer token](#trust-headlamp) |
| [OpenBao](https://bao.k8s-aux.simlun.se/ui/) | Manage secrets and encryption keys | [Administrator token](#openbao) |
| [Zot registry API](https://registry.k8s-aux.simlun.se/v2/) | Pull or publish container images | [Anonymous pulls, authenticated pushes](#zot) |

### Trust Headlamp

Paste this read-only token into Headlamp. The Nodes page should show
`trust-cp1`.

```zsh
make -s --no-print-directory -C clusters/trust headlamp-login-token | pbcopy
```

### OpenBao

**Administrators only.** This command issues a non-renewable token with
unrestricted `root` access to OpenBao for one hour.

```zsh
make -s --no-print-directory -C clusters/trust openbao-ui-token | pbcopy
```

Choose **Token** on the sign-in page and paste the token.

### Zot

Pull images from `registry.k8s-aux.simlun.se` without signing in. Only
the `publisher` account can push images under `homelab/**`. Follow the
[publishing procedure](../runbooks/trust-zot.md#publish-the-first-image)
to pass its password from OpenBao to the container client.

## Backup

| Service | What you can do | Access |
| --- | --- | --- |
| [Headlamp](https://headlamp-backup.k8s-aux.simlun.se/) | Check Garage workloads and node resource usage | [Viewer token](#backup-headlamp) |
| [Garage administration](https://garage.k8s-aux.simlun.se/) · [rollout pending](../.worklog/doing/garage-web-ui.md) | Manage Garage, buckets and keys | [Full admin token](#garage-administration) |
| [Garage S3 API](https://s3.k8s-aux.simlun.se) | Store and retrieve objects in a bucket | [S3 access keys](#garage) |

### Backup Headlamp

Paste this read-only token into Headlamp. The Nodes page should show
`backup-cp1`.

```zsh
make -s --no-print-directory -C clusters/backup headlamp-login-token | pbcopy
```

### Garage administration

**Operators only.** After [rollout](../.worklog/doing/garage-web-ui.md),
open [Garage](https://garage.k8s-aux.simlun.se/) on the trusted LAN in
a fresh private browser window. Check the hostname and HTTPS certificate.
This one-hour token grants **full Garage administration**. It can expose
S3 secrets, delete data and issue credentials that outlive the session.

Disable clipboard history and sync. In a Backup admin shell or regular
terminal, run the following command and keep the printed token name for
[revocation](../runbooks/backup.md#verify-garage-administration).

```zsh
make -s --no-print-directory -C clusters/backup garage-login-token | pbcopy
```

Paste into the admin token field, decline password saving and clear the
clipboard immediately. Never use the permanent server token. Garage stores
the login in browser local storage. Choose **Sign Out**, close all private
windows and revoke the token when finished. Signing out alone leaves it
valid until expiry.

### Garage

Ask the homelab operator for a bucket name, access key ID and secret
access key scoped to that bucket. Configure your S3 client with those
credentials and the following settings.

| Setting | Value |
| --- | --- |
| Endpoint | `https://s3.k8s-aux.simlun.se` |
| Region | `garage` |
| Addressing | Path-style |
| Signing | AWS Signature Version 4 (SigV4) |

Opening the endpoint in a browser without credentials returns HTTP 403
(`AccessDenied`). [Signed transfers](backup-and-restore.md#other-backup-coverage)
have been verified with temporary keys. A [standard process for issuing long-term client credentials](../.worklog/todo/1-planned/plan-other-backup-coverage.md)
is still pending.

## Pi

[Planned](../.worklog/todo/1-planned/prepare-pi-bootstrap.md). No services are available yet.

## Metal

[Planned](../.worklog/todo/3-deferred/prepare-metal-bootstrap.md). No services are available yet.
