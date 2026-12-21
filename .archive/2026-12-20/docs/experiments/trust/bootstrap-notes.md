# Trust bootstrap and recovery experiments

Historical record from [the Trust bootstrap revision](https://github.com/simlun-ai/homelab/tree/b887aa32e3b9a9da3a60187ad79bcbd6e620a9ed). The commands, paths and open questions below reflect the state at the time of the experiments. Use the [current installation runbook](../../../../../docs/installation/02-trust.md) to operate or rebuild Trust.

## Coordinator ACME verification (2026-11-10)

The operator created and wrapped `homelab-ups-aux-dns`, committed the token's
ciphertext in the private repository and updated the parent submodule pointer.
The coordinator tools play passed (`ok=7`, `changed=4`, no failures). With
`acme@simlun.se`, the initial attempt passed issuance but failed during renewal.
After the correction in [PR #23](https://github.com/simlun-ai/homelab/pull/23),
the operator reran the full rehearsal and reported both PASS results: staging
issuance and renewal with the same TLS key, followed by removal of the disposable
ACME workspace. A subsequent query to `1.1.1.1` for
`_acme-challenge.kms.k8s-aux.simlun.se` TXT returned no records.
**Full staging rehearsal acceptance passed.** Durable wrapped ACME state,
production certificates, scheduled renewal and the TCP/TLS listener were pending at that point. See [step 01](../../../../../docs/installation/01-main-coordinator.md#prepare-cloudflare-and-acme)
and the [disposable staging walkthrough](acme-staging.md#run-the-staging-rehearsal).

## Wrapped state lifecycle verification (2026-11-11)

The operator installed the state helpers and successfully initialized, recovered
and renewed, explicitly recreated, and recovered/renewed the replacement staging
state. The earlier implementation left one current wrapped record and three
archives in the workstation private checkout. This verified real issuance,
YubiKey wrapping and independent recovery of both identities.

The subsequent custody decision removes the requirement to commit these ACME
records: current state and archives belong only on the coordinator. The
[revised instructions](../../../../../docs/installation/trust-kms-cloudflare.md#move-the-existing-staging-record-to-the-pi)
import the existing record without new issuance or deleting local files. The
coordinator-local import and default recovery/renewal subsequently passed as recorded below. Losing its SD card
uses explicit ACME/TLS recreation; the Cloudflare token remains independently
recoverable from the private repository. Node KMS/Talos authority is unchanged.

Coordinator-local results (2026-11-11): the tools play completed with `ok=11`,
`changed=3`, `unreachable=0`, `failed=0`. YubiKey-verified import succeeded and
left workstation files unchanged. Default recovery fetched the wrapped state
from the Pi, recovered the ACME state and DNS token, renewed the staging
certificate, wrapped and independently recovered the updated state, and
published the ciphertext on the coordinator. The helper reported archival of
the previous ciphertext there. The operator then explicitly recreated the
staging identity, wrapped and independently recovered it, published the
replacement on the Pi with reported archival, and successfully recovered/renewed
that replacement. **The full coordinator-local staging lifecycle passed.**
Production issuance, scheduled renewal and the TLS listener were pending at that point.

## Production certificate attempt (2026-11-11)

The tools play passed on `ups-aux` (`ok=11`, `changed=3`, no unreachable hosts or
failures). Production initialization reported issuance starting, then failed
before wrapping/publication. Native Certbot 4.0.0 reproduction identified a
renewal-file parsing defect: top-level lineage metadata was not accepted by
the original INI check. The fix accepts the native layout and adds safe
stage-specific failure diagnostics. Reinstall the corrected helper and retry
according to the [production guide](../../../../../docs/installation/trust-kms-cloudflare.md#production-certificate-provisioning-and-recovery).
Production acceptance was pending after this failed attempt; the successful
corrected-helper follow-up is recorded below. Issuance may have completed before
the failed check; avoid repeated production retries.

## Production initialization and recovery verification (2026-11-11)

After the parser fix, the operator's tools play passed (`ok=11`, `changed=1`,
`unreachable=0`, `failed=0`). Production initialization verified the exact
certificate name, matching private key, validity and system-trusted chain,
wrapped and independently recovered the updated state, and stored its
ciphertext on the coordinator. Default recovery then fetched and recovered that
state, checked renewal, reverified the certificate, and reused it because
renewal was not due. The helper reported no state changes to publish, so it
performed no new wrapping/publication or archival for unchanged state.
**Production initialization and certificate-reuse recovery passed.** Actual
production renewal/expiry and live Talos authentication/unlock remain pending.

## Locked production TLS verification (2026-11-11)

The ACME tools play passed (`ok=11`, `changed=0`, `failed=0`). The first
`kms-stage` attempt stopped during the status check because the coordinator's
APT protobuf lacked `GetMessageClass`. After [PR #29](https://github.com/simlun-ai/homelab/pull/29)
switched to `GetMessages`, staging passed (`ok=18`, `changed=2`, `failed=0`)
and status showed KMS locked and TLS disabled.

YubiKey authorization recovered and reused the wrapped production certificate
without republishing ACME state. The listener became active at `10.10.0.5:443`.
The workstation verified system trust and the hostname `kms.k8s-aux.simlun.se`.
Both Seal and Unseal returned `FAILED_PRECONDITION`. Restart produced a new
daemon instance with KMS locked, TLS disabled and no endpoint. The workstation
check failed as expected while TLS was disabled. Reauthorization restored the
listener with the same certificate, and both RPCs again reported KMS locked.
The certificate expires at `2027-02-08T23:55:15Z`.

## Native Talos KMS rehearsal in QEMU (2026-11-11)

Talos v1.14.5 booted in maintenance mode from the verified amd64 ISO and
reported QEMU UUID `5c73da99-dfe7-48b3-8687-5d0b46dbe647`. The guest TCP
probe reached `kms.k8s-aux.simlun.se:443` through QEMU user networking.
The `EPHEMERAL` encryption patch and full VM machine config passed strict
metal validation. The installation used the disposable 16 GiB VirtIO disk
`/dev/vda`.

With the rehearsal key authorized, Talos opened the encrypted `EPHEMERAL`
volume with `KMSKeyHandler` in slot 0, marked `/dev/vda6` ready, and mounted
its mapper device at `/var`. The authenticated Talos API provided the boot
log. The attached log shows the successful open of the encrypted volume;
the initial Seal RPC was not separately captured.

With KMS locked, a later boot log showed Talos attempting to reopen
`EPHEMERAL` on the same partition. Unseal returned
`FailedPrecondition: KMS locked`, the volume entered the failed state,
and Talos retried. The workstation separately verified trusted TLS and
locked Seal and Unseal. The operator had not yet initiated a deliberate
reboot for the locked test when that log was collected. The sequence does
not establish that locking KMS closed an already-mounted volume.

The operator then deliberately rebooted the VM from the same virtual disk
with KMS locked. The fresh boot log showed Unseal in slot 0 return
`FailedPrecondition: KMS locked`. `EPHEMERAL` on `/dev/vda6` moved from
waiting to failed, and subsequent retries received the same response.

The operator removed the runtime systemd override and restarted `ups-aux`'s
KMS service with `serve-locked` and no `--vm-rehearsal` flag. Production TLS
reauthorization reused the existing certificate. Status reported active TLS at
`10.10.0.5:443` and locked KMS. The workstation again verified system trust,
the hostname, and locked responses from both Seal and Unseal.

## Enable the disposable QEMU KMS policy

Use this only for the disposable Talos VM with system UUID
`5c73da99-dfe7-48b3-8687-5d0b46dbe647`. The UUID scopes the key policy;
it is a caller-supplied identifier, so the existing trusted-network boundary
still applies. The VM must use a virtual disk dedicated to the rehearsal.

Stage the updated service first with `make -C support/ups kms-stage HOST=ups-aux`.
On `ups-aux`, install a runtime-only systemd drop-in and restart:

```sh
sudo install -d -m 0755 /run/systemd/system/trust-kms.service.d
sudo tee /run/systemd/system/trust-kms.service.d/90-vm-rehearsal.conf >/dev/null <<'UNIT'
[Service]
ExecStart=
ExecStart=/usr/bin/python3 -I -B /usr/local/lib/trust-kms/trust_kms_service.py serve-locked --vm-rehearsal
UNIT
sudo systemctl daemon-reload
sudo systemctl restart trust-kms.service
```

From the workstation, run `kms-tls-authorize` as above to recover the
production TLS identity for the restarted service. Verify locked TLS with
`kms-tls-check`. When ready to create and reopen the VM's encrypted volume,
open the key window on `ups-aux`:

```sh
sudo /usr/bin/python3 -I -B /usr/local/lib/trust-kms/trust_kms_service.py vm-open
```

This generates one random key in memory and admits only the rehearsal UUID and
key ID. The supervisor limits the window to ten minutes. Complete both Seal and
the first reboot/Unseal during the same window. Locking, expiry or a service
restart discards the key. A later `vm-open` creates a different key, so start
over with a fresh virtual disk if the positive test needs to be repeated.

After the positive check, lock KMS on `ups-aux` and confirm a fresh VM boot
cannot unlock the encrypted volume while TLS still responds:

```sh
sudo /usr/bin/python3 -I -B /usr/local/lib/trust-kms/trust_kms_service.py vm-lock
```

The [QEMU rehearsal record](#native-talos-kms-rehearsal-in-qemu-2026-11-11)
captures the successful native unlock and the locked Unseal rejection.

Finish by removing the rehearsal override and restoring the normal locked unit:

```sh
sudo rm -f /run/systemd/system/trust-kms.service.d/90-vm-rehearsal.conf
sudo systemctl daemon-reload
sudo systemctl restart trust-kms.service
```

Reauthorize production TLS and rerun `kms-tls-check` if leaving the listener active.

## Persistent node key enrollment (2026-11-12)

The operator ran `kms-enroll` for `trust-cp1`. The Pi UUID check, YubiKey
wrapping, and independent recovery all passed. The operator pushed the
ciphertext to the private secrets repository and updated the parent submodule
pointer. Coordinator staging passed with `ok=18`, `changed=3`, and no failures
or unreachable hosts. TLS reauthorization reused the existing production
certificate, and the workstation verified system trust, the hostname, and
locked responses from Seal and Unseal.

The two-window check passed on 2026-11-14. With only the enrolled
`trust-cp1` UUID and generation authorized, the probe confirmed rejection of
an unregistered UUID and sealed a public payload. Explicit lock cleared the
window, and both RPCs reported KMS locked over trusted TLS. The operator
recovered the same wrapped key to open a separate window and unsealed the
original payload. The final lock reported `state: locked`, `remaining: 0`,
and an empty authorization list. This exercised explicit lock and key reuse;
live expiry and Pi boot with encrypted `STATE` remain to be verified.

## Verify the installer boot arguments

Talos v1.14.5 unattended installation tells GRUB to use the command line
embedded in the installer image's UKI. The installer ISO and the installed
boot image are separate assets. The ARM64 manifest and UKI layer matched
their registry digests, and the UKI's `.cmdline` section contained the exact
`ip=` argument from the tested ISO schematic. To repeat the check, this
example uses Docker and LLVM's `llvm-objcopy` on the workstation. It extracts
an image file without running the installer.

```bash
(
  set -euo pipefail
  image='factory.talos.dev/metal-installer/c388d7fe0077e7d054f4a4d76fe7bb0a7fba9741b0ad2569be0a410b2c54f940:v1.14.5@sha256:3d7a3a87e00e553b754a53a08a6890a7b19e00b7bdae28de763c357ee35c24dc'
  schematic=clusters/trust/talos/trust-cp1-early-network.schematic.yaml
  expected=$(sed -n 's/^    - \(ip=.*\)$/\1/p' "$schematic")
  test -n "$expected"
  work=$(mktemp -d)
  container=
  trap 'if test -n "$container"; then docker rm "$container" >/dev/null; fi; rm -rf -- "$work"' EXIT

  docker pull --platform linux/arm64 "$image"
  container=$(docker create --platform linux/arm64 "$image")
  docker cp "$container:/usr/install/arm64/vmlinuz.efi" "$work/vmlinuz.efi"
  llvm-objcopy --dump-section ".cmdline=$work/cmdline" \
    "$work/vmlinuz.efi" "$work/copied.efi"
  tr -d '\000' < "$work/cmdline" | tr ' ' '\n' | grep -Fx -- "$expected"
  echo 'PASS: ARM64 installer UKI contains the tested early networking argument.'
)
```

The original check then ran the retired `install-config-rehearse` target.

The exact match checks addressing, gateway, interface, DNS and NTP as a single
argument. A cold boot from the installed mirror is still needed to verify the
effective arguments and KMS-backed `STATE` unlock on the Pi.

## Pi early boot rehearsal (2026-11-14 UTC)

- The operator's `install-config-rehearse` verified the pinned clients,
  checked render freshness, and passed strict metal validation of the full
  disposable RAID1 and KMS configuration.
- `ups-aux` reported a synchronized clock via systemd-timesyncd, using
  `2.debian.pool.ntp.org` at the time of the check. The Pi separately tested
  the candidate Cloudflare NTP address `162.159.200.1`.
- Image Factory schematic
  `c388d7fe0077e7d054f4a4d76fe7bb0a7fba9741b0ad2569be0a410b2c54f940`
  produced the custom Talos v1.14.5 ARM64 rehearsal ISO. The USB write matched
  the downloaded ISO byte for byte over the image length.
- Before applying an install config, the Pi reported the intended `ip=`
  argument, `10.10.0.10/24` on `enabcm6e4ei0`, a boot default route and a
  resolver at `10.10.0.1`, and `synced: true`.
- A temporary five-minute TCP probe from that boot reached
  `kms.k8s-aux.simlun.se:443` with `success: true` and an empty
  `lastError`. Installed-media argument persistence, TLS verification
  and encrypted volume unlock were outside this rehearsal.

## Production Talos identity and install validation

The operator's offline rehearsal passed with the digest-pinned ARM64 installer.
The first production validation stopped before config generation because the
expected Talos bootstrap record was unavailable locally. The operator
initialized the production identity, then successfully recovered it and ran
`install-config-validate` against the full RAID1 and KMS configuration.
The operator committed and pushed the wrapped record in the private submodule
and pushed the updated parent pointer. Installation and Pi cold boot are the
next hardware checks.

## Installed Pi cold boot and encrypted unlock (2026-11-15)

Talos accepted the install configuration and announced a reboot. The console
stopped at `psci: CPU3: killed (polled 0 ms)`. The operator power-cycled the
Pi with the USB installer removed and the UEFI microSD card in place. The
installed system answered at `10.10.0.10` and accepted the authenticated
Talos admin client.

The installed kernel command line contained the expected early network
argument. Linux assembled `/dev/md127` with two of two RAID1 members.
`STATE` on `/dev/md127p3` initially reported missing encryption config and
then DNS failures through `127.0.0.53`. The retries recovered. Talos opened
`STATE` and `EPHEMERAL` on `/dev/md127p4` through the KMS handler in slot
0, and both volumes reached `ready`.

The operator then explicitly locked KMS. Status showed `state: locked`,
`remaining: 0`, and `authorized: []`. Degraded mirror boot, member replacement,
and workload networking remain to be verified.

## Kubernetes bootstrap and readiness

Talos accepted the bootstrap request on `trust-cp1`. Using a kubeconfig kept
in memory, the operator verified that the Kubernetes API returned `ok` at
`/readyz` and that `trust-cp1` was `Ready` as a control plane at
`10.10.0.10`, running Kubernetes v1.37.1 on Talos v1.14.5. All seven
`kube-system` pods were running and ready, including both CoreDNS replicas,
Flannel, and kube-proxy.

On 2026-11-16, the operator ran the workload networking smoke test in a
temporary namespace. CoreDNS at `10.240.0.10` resolved the fully qualified
Service name to its expected ClusterIP, `10.240.103.175`. The client received
the expected HTTP response both directly from the server pod at `10.128.0.7`
and through the ClusterIP. The temporary namespace was deleted successfully.
This verifies workload networking on the single-node cluster.

## Locked cold boot and same-boot recovery (2026-11-16)

The operator confirmed KMS was locked, cleanly shut down `trust-cp1`, and
powered it on from the installed mirror with the USB installer removed.
After initial DNS retries, Talos repeatedly reported
`FailedPrecondition: KMS locked` while trying to unseal `STATE`.

The operator opened a window with the enrolled wrapped node key while the Pi
kept running. On that same boot, `STATE` reached `ready` at 20:22:16 UTC and
`EPHEMERAL` followed at 20:22:21 UTC. The operator locked KMS again and
confirmed zero time remaining and an empty authorization list. With KMS locked,
Kubernetes `/readyz` returned `ok`, `trust-cp1` was `Ready`, and all seven
system pods were running and ready.

## Intenso-only RAID1 boot (2026-11-16)

With the Silicon Power Ace A5X disconnected, the installed Pi booted from
the Intenso SSD. The OS array reported RAID1 metadata 1.0 and
`[2/1] [U_]`. Both encrypted volumes reached `ready`: `STATE` on
`/dev/md127p3` and `EPHEMERAL` on `/dev/md127p4`. Kubernetes `/readyz`
returned `ok`, `trust-cp1` was `Ready`, and all seven system pods
were running and ready.

The operator shut down the Pi, reconnected the Silicon Power SSD, and booted
with both members attached, selecting the Intenso in UEFI. `/proc/mdstat`
initially reported recovery in progress. A later check confirmed RAID1
metadata 1.0, `[2/2] [UU]`, and no recovery or resync in progress. The mirror
was healthy before the Silicon Power-only test.

## Silicon Power-only RAID1 boot (2026-11-16)

After confirming a healthy mirror, the operator shut down the Pi,
disconnected the Intenso, and booted with only the Silicon Power Ace A5X
and the UEFI microSD. The installed RAID1 array reported metadata 1.0 and
`[2/1] [_U]`. Both encrypted volumes reached `ready`. Kubernetes
`/readyz` returned `ok`, `trust-cp1` was `Ready`, and all seven system
pods were running and ready.

Both OS SSDs booted independently. After the Silicon Power-only boot, the
operator reconnected the Intenso and booted with both drives attached.
Recovery progressed to completion. The final `/proc/mdstat` showed RAID1
metadata 1.0, `[2/2] [UU]`, and no recovery or resync in progress.

## Live KMS window expiry (2026-11-16)

With the Pi running, the operator opened a fresh window for the enrolled
`trust-cp1` key and confirmed it was active with about 59 minutes and
42 seconds remaining. After letting the window expire, status showed the same
daemon instance and request ID, with `state: locked`, `remaining: 0`, and
`authorized: []`. The workstation verified system-trusted TLS and locked
responses from both Seal and Unseal.

## Milestone tracker

| # | Stage | Exit criteria | Status |
| --- | --- | --- | --- |
| 0 | Identity and working baseline | Names/IP/roles and owning files agree; branch and roadmap established | In progress — baseline recorded; branch created |
| 1 | Provisioning contract and scoped tools | Agree on declarative node/disk schema, `clusters/trust/` layout, version pins, `make` entry points and safe secret-handling approach; implement the minimum needed | Pending |
| 2 | KMS protocol and recovery decisions | Specify per-node wrapped key context, seal/unseal envelope, TLS endpoint and certificate handling, session authorization, early boot DNS/NTP, admission restrictions, and independent loss recovery | Payload/session behavior, endpoint and sequence approved; wire details proposed; UUID/time/admission/recovery choices pending |
| 3 | `ups-aux` KMS implementation | Service and Ansible configuration deployed; authorized `Seal`/`Unseal`, expiry, restart and fail-closed checks verified independently of Kubernetes/OpenBao | Locked TLS, restart, authorized RPCs across windows, and automatic live window expiry verified |
| 4 | Pi 4 UEFI live-boot experiment | EDK2 card cold-boots; generic ARM64 Talos installer sees Ethernet, memory and explicitly identified disks; evidence recorded below | In progress — UEFI/Talos maintenance boot, full memory and UUID/link continuity across the RAM-cap cold boot verified; all four candidate SSDs detected on the Pi with matching ATA links and capacities across a cold boot |
| 5 | OS storage and machine configuration | Confirm supported bootable MD RAID1 path, immutable disk selectors, pre-`STATE` networking and KMS-backed `STATE`/`EPHEMERAL` settings; validate before destructive actions | Pending |
| 6 | Install encrypted Talos | Deliberately install onto assigned OS disks only; cold boot with the independent KMS authorized; encrypted volume coverage verified | Passed 2026-11-15 |
| 7 | Bootstrap Kubernetes | Bootstrap the single control-plane node; verify API, node readiness, system pods, DNS and Flannel networking | Passed 2026-11-16, including workload DNS, same-node pod traffic, and ClusterIP routing |
| 8 | Recovery and repeatability | Verify KMS locked/unlocked cold boots, expiry and failure modes, OS mirror degraded boot/recovery, and documented reproducible rebuild | Locked cold boot, same-boot recovery, and Intenso-only boot passed; mirror restored between tests; Silicon Power-only boot passed; final mirror restoration and live KMS window expiry passed; replacement rehearsal passed; rebuild checklist documented; full rebuild not rehearsed |

**Milestone boundary:** Stage 7 is the first target. Do not expand into OpenBao, ZFS LocalPV, ingress, certificates, monitoring, backups or the dependent-cluster KMS adapter until the basic encrypted Trust cluster is working. Stage 8 validates that milestone's recovery characteristics before treating the installation as production-ready.

## Decisions to settle as we go

| Topic | Current direction / unresolved question |
| --- | --- |
| Cluster and node identity | `trust` / `trust-cp1` agreed; stable API endpoint agreed in [network.md](../../../../../docs/network.md#kubernetes-api-endpoint), DNS resolution verified 2026-11-08 |
| Networking | VLAN 10, `10.10.0.10/24`, gateway `10.10.0.1`; current proposed pod/service CIDRs and Flannel are in [network.md](../../../../../docs/network.md). Pre-`STATE` DNS and NTP details TBD |
| Provisioning | **Decided:** native single-document Talos patches organized by cluster/role/node are authoritative; commit a deterministic public multi-document per-node render and enforce regeneration through CI. No custom node schema. Full Talos generation + secret handling TBD |
| Versioning and upgrades | Agreed: explicit Talos, Kubernetes and kubectl version pins, with Kubernetes selected from the target Talos release's recommended/default Kubernetes version and kubectl chosen to match. `talosctl` matches Talos. Upgrade Talos first, verify health, then upgrade Kubernetes separately; check compatibility and supported upgrade paths before either action. Selected: Talos `v1.14.5`, Kubernetes `v1.37.1`, kubectl `v1.37.1`; talosctl follows Talos. Scoped Linux CLI acquisition, checksums and public-bundle validation implemented; hardware deployment unverified |
| Boot | First experiment is SD-first EDK2/UEFI plus generic ARM64 Talos installer; supported behavior and firmware boot dependency must be verified |
| Storage | Two explicitly assigned OS disks are intended for MD RAID1; confirm stable identities, Talos compatibility, metadata format, degraded boot and replacement before any destructive installation. Separate encrypted ZFS data disks are **out of scope and protected** |
| Encryption | KMS-backed `STATE` and `EPHEMERAL` on the **initial** installation. Talos bootloader/kernel still require readable boot components; no claim of fully encrypted boot media |
| KMS | Dedicated coordinator service on `ups-aux`, independent of Trust and OpenBao; YubiKey-authorized one-hour key window, TLS and encrypted wrapped records per [security policy](../../../../../docs/security/security.md#trust-bootstrap-kms). See the [draft service contract](../../../../../docs/security/trust-bootstrap-kms.md); review and independent recovery details pending |
| Secret handling | Never write plaintext Talos machine secrets, talosconfig, kubeconfig, KMS keys or unsealed material to workstation disk. Final generation/transport/bootstrap workflow TBD |

## Version-selection and upgrade policy (agreed)

- The Talos release **drives** selection of the Kubernetes version for a cluster. Review the selected Talos release's default/recommended Kubernetes version and supported Kubernetes range; record the chosen compatible Kubernetes version explicitly rather than deriving it automatically at runtime.
- Record **explicit pins** for Talos, Kubernetes and `kubectl` in the Trust cluster scope. Keep `talosctl` at the selected Talos version and `kubectl` at the selected Kubernetes version (or an explicitly reviewed compatible patch release). The exact file schema and acquisition/checksum implementation are part of provisioning design.
- Do not update pins automatically when upstream releases appear. Changing a version in Git does not itself upgrade any running node or Kubernetes components.
- Normally perform the Talos and Kubernetes upgrades in the **same planned maintenance session**, as two separately verified operations: preflight supported version/upgrade paths and encryption/KMS recovery, upgrade Talos, verify node/Talos API and Kubernetes health, then run the supported Kubernetes upgrade procedure and verify final health. If the old Kubernetes version is incompatible with the target Talos version, plan an intermediate supported path rather than applying that order blindly.
- Treat Trust as a single-node cluster with expected workload/API downtime during reboot or control-plane maintenance. Record actual upgraded versions, health checks and recovery steps. Do not conflate `kubectl` client pinning with upgrading the Kubernetes control plane.

**Initial version selection:** Talos `v1.14.5`, Kubernetes `v1.37.1` (Talos 1.14.5 default), kubectl `v1.37.1`; talosctl follows `v1.14.5`. The committed `clusters/trust/versions.yaml` is a declaration, not proof of provisioned tooling or a deployed cluster. See [Talos v1.14.5 release](https://github.com/siderolabs/talos/releases/tag/v1.14.5) and [release constants](https://github.com/siderolabs/talos/blob/v1.14.5/pkg/machinery/constants/constants.go).

## Native configuration sources and committed render (Point 2)

**Decided:** `clusters/trust/talos/patches/` holds native Talos typed-document fragments, ordered cluster-wide → control-plane → node-specific. Each fragment owns a separate Talos document (no duplicate `apiVersion`/`kind`/`name`). The renderer deliberately assembles documents instead of reimplementing Talos strategic merge semantics. Add new fragments only when a supported Talos configuration field is needed.

`clusters/trust/talos/rendered/trust-cp1.yaml` is committed for inspection and historical review. It is generated, never hand-edited. `make -C clusters/trust render` updates it; `make -C clusters/trust check-rendered` verifies exact content in CI. The current output is a **partial non-secret patch bundle**, not a deployable MachineConfig: defaults, cluster PKI, KMS, disk configuration and other security-sensitive material will only be included when a complete config is produced in memory during the later secret-handling work. The two pipelines must use the **same source patches and order**. CI freshness/heuristic secret checks are not an attestation that an arbitrary YAML file contains no sensitive values.

Current authored documents specify pod/service CIDRs, hostname, and provisional static networking. Network interface identity and validity against pinned Talos still require live hardware and Talos-specific validation. See [Trust cluster README](../../../../../clusters/trust/README.md).

## Talos secrets lifecycle (Point 3)

**Decision: generate once, recover consistently.** Trust's Talos machine
identity and cluster PKI are generated once using the pinned native
`talosctl gen secrets` command. Authenticate and wrap the result under
`homelab-wrap-v1` using the existing YubiKey-based library; persist only
the encrypted record in the private records submodule. Every subsequent
installation, repair, configuration render or rebuild must recover the
**same** bootstrap secret bundle. Missing, corrupt or mismatched records
are fatal: never silently generate replacement cluster credentials.

**Agreed recovery model:** `homelab/v1/trust/talos/bootstrap/r1` is the durable
Talos authority; reissue client credentials from that material rather than
maintaining a separate wrapped `talosconfig`. No production bootstrap bundle
has been created yet. Routine client lifetime is a 24-hour target under the
[administration policy](../../../../../docs/security/security.md#trust-administration-credentials).
Kubernetes credential recovery/lifetimes remain undecided; see the
[YubiKey catalogue](../../../../../docs/security/yubikey.md). Add only actually generated records
to the manifest. The independent coordinator KMS key is a separate secret.

**Configuration and delivery:**
1. Explicit one-time initialization, with operator intent and YubiKey touch,
   generates Talos secrets in a protected memory-only execution workspace,
   verifies authenticated wrapping, and creates ciphertext exclusively.
   Existing records must cause an error rather than being overwritten.
2. For every deployment, unwrap that same record after YubiKey authorization.
   Use pinned Talos config-generation and validation with the exact same
   native source patches used by the committed public render.
3. The committed public YAML stays a non-secret inspection bundle, not an
   apply-ready MachineConfig. The complete secret-bearing configuration,
   talosconfig and kubeconfig live only in the protected memory workspace.
4. Use explicit node targets and Talos-supported apply mechanisms to supply
   the complete configuration. Do not pass the public render directly to
   `talosctl apply-config`; never place plaintext in shell arguments,
   environment variables, logs, disk-backed temporary files or Git.
5. Rebuilds first verify independently accessible wrapped records, approved
   Talos version, and KMS recovery. Repeatable configuration generation must
   not rotate the identity.

**Implementation gates (not yet satisfied):** verify the exact Talos 1.14.5
secrets/config generation and validation CLI behavior; define the bundle
format, record filenames and admin credential recovery; establish a
private, size-limited RAM-backed workspace with checked mount type and
permissions, approved OS swap protection, no core dumps or insecure subprocess temporary
files or logging; and test create/recover/apply preparation using only
disposable secret material. If any safety prerequisite cannot be established,
fail closed. The later provisioning helper must verify no plaintext survives
outside process memory/RAM-backed storage on success or failure.

**Implemented initial helper:** `scripts/trust_talos_secrets.py` provides explicit `init` and pipe-only `recover` actions. It uses native `talosctl gen secrets --output-file -` and existing `homelab-wrap`/`homelab-unwrap` CLIs, requires exact absolute executable paths, rejects existing records and unprotected/unverified swap, hardens the process, and never writes plaintext files. It has mocked orchestration tests and disposable subprocess/Git regression tests; the disposable pinned-tool/YubiKey rehearsal passed on `simlun-x1` on 2026-11-07. Recovery bounds output and subprocess time and emits only after successful, nonempty unwrapping. The private-record path must be a tracked, initialized Git submodule. No admin credential generation, full machine configuration, Talos installation, or apply command is implemented. The direct-to-pipe flow means no memory-backed filesystem is required for *this helper*, but future native `gen config` consumption must still satisfy the memory-only workspace constraints. See
[security policy](../../../../../docs/security/security.md#secret-handling-boundary),
[helper implementation](../../../../../docs/security/helper-implementation.md), and
[wrapped-record storage](../../../../../docs/security/encrypted-record-storage.md).

The disposable rehearsal is now implemented as
`make -C clusters/trust secrets-rehearse`; see the
[rehearsal instructions](talos-tooling.md#disposable-secret-rehearsal).
It uses an isolated ciphertext repository and a distinct wrapping context,
checks exact in-memory recovery plus overwrite/corruption/missing-record
failures, and leaves the production identity untouched. The operator's actual Talos/YubiKey rehearsal **passed** on `simlun-x1`
(Linux amd64) on 2026-11-07, with the implementation at `d7cf86b` and HSM pin
`c4430a3`: exact in-memory recovery, overwrite refusal, damaged-ciphertext
rejection, missing-record rejection and temporary-repository cleanup all passed.
No production Trust identity was created.

**Workstation swap finding (2026-11-07):** On `simlun-x1`, active swap is
`cryptoswap` on `/dev/nvme0n1p2`, with mapping UUID `CRYPT-PLAIN-cryptoswap` and
crypttab entry `cryptoswap /dev/nvme0n1p2 /dev/urandom swap,initramfs`.
The operator also verified `/etc/crypttab` as `root:root 664`. Group `root`
(GID 0) is trusted to write this configuration; non-root ownership, write access
by other groups, and world write access remain rejected. The guard correction
was merged through [HSM PR #10](https://github.com/simlun-ai/homelab-hsm/pull/10);
the parent code pin now uses the merged upstream main revision.
The operator's output supports random-key encrypted swap under normal boot
activation. Agreed to allow this under the shared
[workstation policy](../../../../../docs/security/security.md#secret-handling-boundary), replacing
the blanket no-swap guard in Trust. No swap configuration was changed. The
updated runtime swap check passed during the successful workstation rehearsal.

## Scoped tooling and native validation (Point 4)

Implemented `tools`, `check-tools`, and `validate` alongside the existing render
commands. Release pins remain centralized; downloaded clients are cluster-local
and verified against reviewed upstream SHA-256 values. CI runs native strict
validation of the public bundle offline after tool acquisition. See the
[Trust operating instructions](../../../../../clusters/trust/README.md#scoped-tools-and-validation).

On 2026-11-07, the operator verified `make -C clusters/trust tools` and
`make -C clusters/trust validate` on `simlun-x1` (Linux amd64), using the
Point 4 implementation from commit `ff42ab0`. Both pinned clients passed
checksum verification, the committed render matched its patches, and native
Talos validation passed for metal mode. Linux arm64 download metadata is provided but
execution on an arm64 workstation is not yet verified. This does not validate a
complete secret-bearing machine configuration or any physical installation.

## Full configuration and administration credential rehearsal

Implemented `make -C clusters/trust config-rehearse`, using disposable secrets,
the committed native patches and sealed anonymous memory descriptors. Native
Talos generation and strict validation pass on amd64; native client-info checks
also pass for fresh and reissued administration credentials from the same bundle.
CI repeats this preparation without network access. See the
[rehearsal contract](talos-tooling.md#offline-configuration-rehearsal).
The hostname patch now disables automatic hostname selection explicitly so it
can merge with Talos-generated defaults without conflict.

**Operator verification passed on 2026-11-08:** `simlun-x1` (Linux amd64),
commit `d12de94`, `make -C clusters/trust config-rehearse`. The operator reported
all checks passing: sealed anonymous descriptors, native strict metal-mode
validation of the generated configuration, rejection of invalid supplied secrets
without implicit regeneration, administration credential issuance/reissuance
from the same bundle, and descriptor cleanup without named plaintext files.
This establishes a disposable preparation path, not deployable Trust settings
or actual node access. The stable endpoint and Talos recovery/lifetime policy are now agreed;
production identity creation, issuance from recovered bootstrap material, KMS/disk
configuration, Kubernetes credential retrieval and apply operations remain gated. No additional wrapped administration record has
been created; native client reissuance from bootstrap material is demonstrated.

## Endpoint and administration decisions (2026-11-08)

The [network overview](../../../../../docs/network.md#kubernetes-api-endpoint) owns the agreed
production API URL and direct-node DNS mapping. The operator configured and
verified DNS on 2026-11-08 via the gateway and workstation resolver;
the configuration rehearsal deliberately retains its `.invalid` endpoint.

The [security policy](../../../../../docs/security/security.md#trust-administration-credentials)
owns the bootstrap-authority and 24-hour routine client decision. Pinned-source
inspection confirms offline native signing supports the target lifetime, while
`config new` needs a live node. The offline signing tools require named paths,
and the protected named-file workflow is now implemented in the separate
credential rehearsal below.
Native offline 24-hour CSR/signing was smoke-tested with fixed public dummy
CA/client keys; issuer signature, client key match, role, client-auth usage and
expiry passed. This is not verification of the protected-memory bootstrap
recovery workflow or node authentication. The existing configuration rehearsal
still exercises native one-year credentials. No production secrets were created by these checks. DNS was subsequently
configured and verified as recorded above.

## Protected 24-hour client issuer

Implemented `make -C clusters/trust credentials-rehearse`; see the
[workspace and rehearsal contract](talos-tooling.md#protected-24-hour-credential-rehearsal).
It uses a disposable native CA, issues a 24-hour client with native commands,
checks the certificate/key/role/expiry and inspects the assembled talosconfig.
Filesystem admission, cleanup, resource-limit and certificate-policy unit tests
pass; CI runs native issuance offline on a dedicated tmpfs mount.

**Operator verification passed on 2026-11-08:** `simlun-x1` (Linux amd64),
commit `bd1e759`, `make -C clusters/trust credentials-rehearse`, using `/dev/shm`.
All checks passed: issuer signature, client key match, `os:admin` role,
client-auth usage, 24-hour expiry, native talosconfig assembly/inspection and
RAM workspace cleanup. The scoped tools verified Talos `v1.14.5` and kubectl
`v1.37.1`. No production bootstrap bundle was generated or recovered.

The reusable issuer accepts existing CA PEM material. Extraction and integration
with a disposable wrapped Talos bundle are implemented in the recovery rehearsal
below; selected production endpoints and live-node authentication remain pending. The
previous `config-rehearse` target still tests native default one-year generation.

## Wrapped recovery and reissuance rehearsal

Implemented `make -C clusters/trust recovery-rehearse`; refresh the helper
environment first with `make -C support/hsm tools` for the pinned offline YAML
parser. See the [rehearsal contract](talos-tooling.md#wrapped-recovery-rehearsal).
The target wraps a disposable native bootstrap bundle and recovers it twice,
validates generated machine configurations against the public patches, and
issues fresh 24-hour clients from the recovered Talos authority. It checks
machine/client CA continuity, unchanged recovered input and ciphertext, and
fresh client keys/certificates. Temporary ciphertext Git fixtures and RAM
workspaces are removed on completion. CI uses real wrapping with a public fake
responder; the native CI rehearsal passed. No production identity,
node authentication, installation or apply is performed.

**Operator verification passed on 2026-11-08:** `simlun-x1` (Linux amd64),
`make -C clusters/trust recovery-rehearse`, using the physical YubiKey and
`/dev/shm`. The pinned clients and public render checks passed. Both recoveries
passed native strict metal-mode machine validation and authority continuity;
fresh 24-hour clients passed certificate policy and native talosconfig inspection.
The final checks confirmed reissuance from the same authority and removal of
the temporary ciphertext repository and RAM workspaces.

## Operating entry points (Point 5)

Agreed separate workflows: initialize the wrapped identity once; install a node
from the recovered authority after KMS/disk readiness; administer using fresh
24-hour clients recovered from that same authority. Installation and routine
administration must never generate a replacement identity. Installation
preparation and explicit apply remain separate; no apply workflow is implemented.

The first administration slice is implemented as `admin-inspect`, which requires
an existing production record and performs local inspection only. Its disposable
`admin-rehearse` counterpart exercises the same path with the physical YubiKey
without creating a production identity. Native CI uses the public fake responder;
the operator also verified the disposable path as recorded below. The wrapper uses context `trust` and derives
the direct Talos node/endpoint from the committed node address; it prints only
public metadata. See the [command contract](../../../../../clusters/trust/README.md#administration-client-inspection).
Live Talos command delivery and authentication remain pending.

**Operator verification passed on 2026-11-08:** `simlun-x1` (Linux amd64),
`make -C clusters/trust admin-rehearse`, with the physical YubiKey and `/dev/shm`.
Pinned-client and render checks passed. Native signing and certificate policy
checks succeeded; local inspection reported context `trust`, endpoint and node
`10.10.0.10`, role `os:admin`, and expiry date `2026-11-09`. The final checks
confirmed removal of protected workspaces and disposable ciphertext. No
production record was created or used, and no node was contacted.

## Coordinator KMS contract draft

The [draft contract](../../../../../docs/security/trust-bootstrap-kms.md) distinguishes existing
approved decisions from proposed wire formats, authorization/session behavior,
TLS/admission rules and independent recovery gates. Source inspection against
Talos `v1.14.5` and `kms-client v0.2.0` confirms the RPC shape, 32-byte unlock
input, ten-second operation timeout and explicit TLS endpoint requirement.
It does not verify stock-image boot behavior, Pi UUID stability, networking,
clock synchronization or recovery. Review the proposed envelope, local protocol and process model; require fixed
public cryptographic vectors as part of the disposable test harness.
No production keys, manifest entries, endpoint configuration or service were
created. Acceptance criteria are recorded; all service/hardware checks were pending at that point.

## KMS walkthrough agreement (2026-11-08)

Approved the five-point [implementation sequence](../../../../../docs/security/trust-bootstrap-kms.md#walkthrough-decisions-2026-11-08):
payload/session behavior, dedicated TLS endpoint, software-only tests,
non-destructive Pi discovery/connectivity, then staged coordinator deployment
and replacement recovery. In particular, a replacement authorization window
requires explicit lock and fresh touch; traffic never extends the hour, and
late results are discarded. The endpoint selection is recorded in
[network.md](../../../../../docs/network.md#required-dns-entries) as pending configuration.
No live test, deployment or production key generation is established by this
agreement. Independent recovery copies/locations must be agreed before
production KMS key creation.

## KMS software core

Implemented `scripts/homelab/trust_kms/` with the exact bounded envelope format,
fixed public HKDF/AES-GCM vector and a controlled-clock session model. Parent
helper tests cover round trips, tampering/malformed input, explicit generation
selection, atomic activation, acknowledgment recovery, expiry/lock/restart,
bounded admission and stale in-flight results. Existing helper CI discovery runs
these software tests without hardware or network calls. See the
[implementation limits](../../../../../docs/security/trust-bootstrap-kms.md#implemented-software-core-and-its-limits):
this record covers the original in-process core. See the
[daemon rehearsal](../../../../../docs/security/trust-bootstrap-kms.md#disposable-loopback-transport)
for the subsequent worker, local authorization and TLS implementation.

**Operator verification passed on 2026-11-08:** `simlun-x1`,
`make -C support/hsm test`, following the KMS core implementation at `8a5d8f9`.
The target completed successfully: its parent suite runs before the component
suite, whose final summary reported 74 tests in 0.195 seconds, `OK`. This records
software-test validation only; it does not establish daemon, transport, physical
YubiKey session authorization, Pi boot or disk-unlock verification.

## Step-by-step working rules

1. Choose **one** pending decision or test; document any preconditions before implementation.
2. Add only the files, commands and checks needed for that step; keep all affected documentation synchronized.
3. Record the relevant commit/revision, selected versions, host/disk identities, real observations and failure/recovery notes **without secret output**.
4. Check a milestone only when its exit criteria have been verified; leave unsuccessful experiments and revised decisions visible.
5. Before running any destructive storage operation, positively identify targets and explicitly exclude the separate Trust data mirror. Never infer a safe disk from `/dev/sdX`, size or apparent emptiness alone.
6. After the operator validates a step, ask whether this roadmap should be updated to record the result.

## Progress log

| Date | Milestone | Evidence / decision | Next action |
| --- | --- | --- | --- |
| 2026-11-06 | 0 — baseline | Started `feat/trust-bootstrap` after the Trust rename; accepted `trust-cp1` and `10.10.0.10`. `ups-aux` base setup previously verified. No Trust disk or KMS tests performed | Review provisioning layout and pinning strategy |
| 2026-11-06 | 1 — version policy | Agreed explicit Talos, Kubernetes and kubectl pins, with Talos driving Kubernetes selection; same-session Talos-first, Kubernetes-second upgrade policy with intermediate health checks | Select and record exact release pair |
| 2026-11-06 | 1 — initial pins | Selected Talos `v1.14.5` and its default Kubernetes `v1.37.1`, matched kubectl `v1.37.1`; declared versions, not installed or verified on Trust hardware | Design scoped tool acquisition and provisioning |
| 2026-11-06 | Point 2 — native patch design | Native layered Talos documents, committed public per-node bundle, CI reproducibility check; no installation or secret-bearing config generation | Point 3: secure generation and transport |
| 2026-11-06 | Point 3 — secret lifecycle design | Generate-once Talos identity with authenticated wrapped-record recovery; full machine config/admin clients remain memory-only. Implementation and testing pending | Implement the helper and recovery tests before operational apply |
| 2026-11-07 | Point 3 — bootstrap helper | Added guarded generate-once and pipe-only recovery helper plus mocked unit tests; no production secrets generated or hardware test executed | Test with disposable keys and pinned toolchain; implement protected config generation/admin access |
| 2026-11-07 | Point 4 — scoped tooling | Pinned Linux clients, reviewed hashes and native strict public-bundle validation implemented; amd64 acquisition/validation tested, no hardware changes | Disposable secret-helper tests and protected complete configuration/admin credential workflow |
| 2026-11-07 | Point 4 — operator verification | `simlun-x1`, Linux amd64: `make tools` verified talosctl `v1.14.5` and kubectl `v1.37.1`; `make validate` passed render freshness, client verification and native metal-mode validation. Point 4 complete; no node installation performed | Test the secret workflow with disposable material |
| 2026-11-07 | Point 3 — operator rehearsal | `simlun-x1`: `make secrets-rehearse` passed all checks with the physical YubiKey and approved encrypted swap; disposable repository removed, no production identity created | Complete protected machine configuration generation and admin credential recovery |
| 2026-11-08 | Configuration — operator rehearsal | `simlun-x1`, commit `d12de94`: `make config-rehearse` passed all checks; disposable material only, no node operations | Decide production API endpoint and client lifetime/renewal, then integrate secret recovery |
| 2026-11-08 | Trust API DNS — operator verification | Cloud Gateway Ultra DNS entry configured; `simlun-x1` resolved the required name through `dig @10.10.0.1` and `getent ahostsv4`; details in [network.md](../../../../../docs/network.md#required-dns-entries) | Implement protected 24-hour Talos client issuance |
| 2026-11-08 | Credentials — operator rehearsal | `simlun-x1`, commit `bd1e759`: `make credentials-rehearse` passed native 24-hour issuance, certificate policy, talosconfig assembly/inspection and cleanup on `/dev/shm`; disposable CA only, no node operations | Integrate wrapped bootstrap recovery with protected generation and client issuance |
| 2026-11-08 | Wrapped recovery — operator rehearsal | `simlun-x1`: `make recovery-rehearse` passed with the physical YubiKey and `/dev/shm`; both recovered bundles produced validated machine configurations and fresh 24-hour clients under the same authority; temporary ciphertext and RAM workspaces removed | Settle initial-installation versus ongoing-operation entry points (Point 5) |
| 2026-11-08 | Administration — operator rehearsal | `simlun-x1`: `make admin-rehearse` passed with the physical YubiKey and `/dev/shm`; native 24-hour client issuance, context/target/role inspection and cleanup verified; disposable identity only | Review remaining installation prerequisites and select the next slice |
| 2026-11-08 | KMS contract — documentation draft | Pinned Talos/proto source inspected; proposed envelope, authorization, failure/recovery behavior and test gates documented; no implementation or deployment | Review contract and resolve open choices before disposable service tests |
| 2026-11-08 | KMS — software core | Envelope/session logic and independent public vector implemented; controlled-clock and race tests pass locally; no service or hardware operations | Review core evidence; proceed with Pi discovery and remaining service integration gates |
| 2026-11-08 | KMS core — operator software tests | `simlun-x1`: `make -C support/hsm test` completed successfully; parent suite followed by the HSM component suite (74 tests, `OK`); no hardware/service operations | Proceed with non-destructive Pi discovery; daemon/transport and deployment gates remain pending |
| 2026-11-08 | Pi firmware — operator verification | SD-first EEPROM step completed; separate firmware microSD card reached UEFI setup; exact EEPROM/UEFI display versions and BOOT_ORDER not captured | Confirm cold-boot settings persistence, then prepare the separately identified Talos ISO USB medium |
| 2026-11-09 | Pi UEFI — cold-boot verification | Operator confirmed UEFI Firmware v1.53 and returned to setup after a full power cycle; settings were unchanged, so modified-setting persistence is not established | Identify and prepare the separate Talos ISO USB medium; keep candidate disks disconnected |
| 2026-11-09 | Talos live boot — operator verification | Manually selected USB installer in UEFI Boot Manager; reached maintenance mode at DHCP `10.10.0.246`; automatic USB selection and hardware/API inspection not yet verified | Run read-only UUID, network, memory and time discovery; preserve discovery-only scope |
| 2026-11-09 | Pi live baseline — operator verification | Scoped read-only queries confirmed Talos v1.14.5 ARM64, observed UUID, Ethernet/MAC at 1 Gbit/s, limited RAM and synchronized time; provisional `eth0` mismatch identified | Disable RAM limit and cold boot; repeat UUID/link/memory/time queries; correct network patch before any apply |
| 2026-11-09 | Pi full-memory cold boot — operator verification | Disabled UEFI RAM cap; TOTAL increased to `7748`; UUID, physical interface/MAC, 1 Gbit/s link and synchronized time retained at DHCP `10.10.0.246` | Inventory disks/adapters read-only; resolve `eth0` mismatch before any apply |
| 2026-11-09 | Trust disks — workstation inspection | Four candidate SATA SSDs inventoried with ATA serials and device links. Intenso showed a DOS/MBR signature. No partitions or mountpoints were listed | Identify adapters, verify Pi detection and finalize disk assignments |
| 2026-11-09 | Trust disks — Pi discovery | Maintenance-mode Talos detected all four 128 GB SSDs simultaneously through the powered hub. Each ATA link matched the workstation, and all four shared WWID `naa.5000000000000001`. The UEFI card and installer were identified separately in the [live disk inventory](../../../../../docs/inventory.md#live-talos-disk-inventory) | Recheck ATA links after a cold boot and choose the OS/data pairs |
| 2026-11-09 | Trust disks — cold-boot recheck | All four ATA links matched the initial Pi discovery and each SSD again reported 128,035,676,160 bytes. The Patriot moved from `/dev/sdd` to `/dev/sdc` and the USB installer from `/dev/sdc` to `/dev/sdd` | Choose and record the OS and data mirror members by ATA link |
| 2026-11-09 | Trust disks — Talos volume probe | Read-only `get discoveredvolumes` reported both assigned OS SSDs as whole disks with 128,035,676,160 bytes each. No named filesystem or partition entries were reported for either. The USB installer was identified separately as ISO9660 with label `TALOS_V1_14_5` | Draft the exact ATA member selector and validate the RAID configuration offline |
| 2026-11-09 | Trust OS RAID1 — operator offline validation | On `simlun-x1`, pinned `talosctl` v1.14.5 accepted the standalone RAID1 draft from `4b44036` with `validate --mode metal --strict`. The draft selects the two assigned OS SSDs by exact ATA link and targets the resulting MD array. | Correct and validate the Pi network patch. Array creation, boot and replacement still require live tests. |
| 2026-11-09 | Trust networking — operator offline validation | On `simlun-x1` at `1bd3ad9`, `make -C clusters/trust validate` confirmed the public render matched its source patches, verified the pinned clients and passed native strict metal-mode validation. LinkConfig targets `enabcm6e4ei0`. | Check the KMS DNS record and prepare a live network-only rehearsal. |
| 2026-11-09 | Trust KMS DNS — operator verification | From `simlun-x1`, `dig @10.10.0.1 kms.k8s-aux.simlun.se A +short` returned `10.10.0.5`. See [required DNS entries](../../../../../docs/network.md#required-dns-entries). | Rehearse static networking on the Pi and check DNS from the node. |
| 2026-11-09 | Trust networking — live rehearsal | Talos accepted the network-only config in five-minute try mode. The Pi answered at `10.10.0.10/24` on `enabcm6e4ei0`, with the default route and DNS resolver at `10.10.0.1`. The KMS hostname resolved to `10.10.0.5` on the Pi, but TCP 443 timed out. The operator confirmed DHCP returned after rollback. | Implement and exercise the coordinator listener and transport, then repeat the Pi probe. |
| 2026-11-09 | Trust KMS — operator loopback TLS rehearsal | On `simlun-x1` at `b2ca4e6`, `make -C support/hsm kms-tls-rehearse` passed on Python 3.13.18 (`Ran 1 test`, `OK`). The untrusted client produced the expected self-signed certificate verification error. | Implement the local authorization socket, expiry scheduler and isolated key worker before coordinator deployment. |
| 2026-11-09 | Trust KMS — operator daemon rehearsal | On `simlun-x1`, `make -C support/hsm kms-tls-rehearse` passed all three tests (`Ran 3 tests`, `OK`). The run covered Unix socket authorization, worker lock, expiry and exit, rejection of a late response, and the TLS Seal/Unseal round trip. The untrusted-certificate rejection was expected. | Prepare coordinator service packaging and locked startup. |
| 2026-11-09 | Trust KMS — locked staging on `ups-aux` | `make -C support/ups kms-stage HOST=ups-aux` finished with `ok=14`, `changed=8`, `unreachable=0`, `failed=0`. The play verified the installed systemd unit and clean locked Unix-socket status. Enabling the UniFi device's **Local DNS Record** restored the coordinator SSH hostname. | Design and stage certificate issuance and the locked TLS listener. |
| 2026-11-11 | Trust networking — KMS TCP probe and rollback | In five-minute try mode, `trust-cp1` at `10.10.0.10` reported `success: true` and an empty `lastError` for `tcp:kms.k8s-aux.simlun.se:443`. The operator confirmed the Pi returned to its maintenance DHCP address `10.10.0.246` after rollback. | Prepare a native Talos TLS and authorized Seal/Unseal rehearsal before encrypted installation. |

Review fixes (2026-11-07): enforce Trust render checks in `make ci`, include cluster Python in lint/type/syntax checks, verify the private Git submodule, and bound secret subprocess capture before releasing recovered bytes. Native public-bundle validation was subsequently implemented in Point 4.

---

**Installation in progress; hardware steps and KMS remain unverified until explicitly recorded below.**

Install the independent Trust cluster after the [main coordinator](../../../../../docs/installation/01-main-coordinator.md) is ready. Firmware-card preparation can be tried separately while the coordinator/KMS work is pending.

Use `10.10.0.10/24` with gateway `10.10.0.1` on `k8s-aux` (VLAN 10) for the installed `trust-cp1` node (`trust-cp1.k8s-aux.lundmark.internal`). Plan for this address to be available before Talos loads encrypted `STATE`, so the node can reach the coordinator's KMS on `10.10.0.5`. The KMS endpoint is selected as `https://kms.k8s-aux.simlun.se`; workstation verification passed, and the Pi's maintenance-mode TCP probe passed, and native TLS and actual pre-`STATE` boot remain to be verified. See the [network overview](../../../../../docs/network.md) for the Trust load balancer pool and proposed Kubernetes CIDRs.

## ZFS extension and module verification (2026-11-17)

The operator regenerated the schematic ID and ARM64 installer reference with
no diff, then verified the OS mirror and Kubernetes were healthy. The initial
upgrade pulled the image but failed to look it up under its tag-plus-digest
name. The digest-only retry completed, drained and uncordoned the node, and
reported a passing post-check.

The Pi initially booted the old schematic. The operator then selected
`talos-v1.14.5~1.efi` in systemd-boot. Talos reported the expected schematic
`6a913c641507a4fc7ff51c595e607d39b4fdfcd80f7cbb6581fe4517a7c21cf3`
and ZFS `2.4.4-v1.14.5`. The module patch dry run showed only the addition
of `KernelModuleConfig` for `zfs`. The live apply succeeded without a reboot.
The module appeared as live in `/proc/modules` and `/dev/zfs` was present.
Automatic boot selection and data-pool setup remain pending.

## Rehearse Trust data recovery on the workstation

1. On `trust-cp1`, create `trust-data/recovery-check` with
   `canmount=noauto` and `mountpoint=/var/lib/trust-zfs/recovery-check`.
   Confirm that its encryption root is `trust-data`. Mount it explicitly,
   write a non-secret fixture, save its SHA-256 outside the pool, then
   unmount it. Use the fixture for the boot and workstation checks.
2. After the Pi reboot check, cleanly export only `trust-data` and shut
   down the Pi before moving the two data SSDs. Leave the OS mirror and
   UEFI microSD in the Pi.
3. On a workstation with compatible OpenZFS, verify the two ATA partition
   links and import only the test pool with `-N`, `readonly=on`, and a
   temporary alternate root. Confirm the pool and both members are online.
   Confirm the key is unavailable before recovery.
4. Recover the original raw key with the YubiKey from the private wrapped
   record. Supply it to `zfs load-key` through a memory-backed input and
   keep the pool's recorded key location. Explicitly mount the test dataset
   read-only and compare the fixture's SHA-256 with the value saved before
   removing the drives.
5. Unmount the test dataset and export the pool before disconnecting the
   drives. Return them to the Pi and verify the mirror is online.

On 2026-11-18, the operator wrote and unmounted the fixture on
`trust-data/recovery-check`. The dataset inherits encryption from
`trust-data`. The SHA-256 of `fixture.txt` is
`3f5b529e80156a0d7348d8f1ae8c7a68d06381dcd8e7415a23a25ebc70660b56`.

### Workstation recovery result

On 2026-11-18, the workstation imported the two ATA members as an
`ONLINE` mirror with `readonly=on` and `cachefile=none`. The workstation
used OpenZFS userspace 2.1.5 and kernel module 2.2.2. Before recovery the
fixture was unmounted and its key was unavailable. The operator recovered
the original key with the YubiKey, mounted the fixture read-only, and
matched the recorded SHA-256. The fixture was unmounted and
`trust-data` exported successfully.

After both SSDs were returned to the Pi, `trust-cp1` reached `Ready`.
`trust-data` and both ATA members were `ONLINE` with zero read, write,
and checksum errors. The pool reported `readonly=off` and
`keystatus=available` with `file:///var/lib/trust-zfs/keys/data.key`.
This completed the workstation recovery rehearsal. The temporary
verification namespace was deleted.

## Rehearse recovery after local ZFS key loss

On 2026-11-18, the operator exported `trust-data` and moved
`data.key` aside on encrypted `EPHEMERAL`. The pool imported `ONLINE`
without mounting datasets and reported `keystatus=unavailable`. Loading
the key from the configured URI failed because the file was missing.

The operator ran `make -C clusters/trust zfs-key-install`. The helper
verified the destination was on encrypted `EPHEMERAL`, recovered the
original key with the YubiKey, and verified the root-owned `0600` file.
`zfs load-key trust-data` loaded the key using the normal local URI. The
operator mounted the fixture read-only and matched the SHA-256 recorded
above. The fixture was unmounted, the restored key matched the temporarily
moved file byte for byte, and the temporary copy and namespace were
removed.

## Inspect Trust ZFS properties with Talos debug

On 2026-11-18, the operator used `talosctl debug` over the authenticated
Talos API to run the installed ZFS tool. For one-off host commands such as
checking ZFS properties, this is the simpler path. The standard debug
container exposes the host under `/host`, so the check needs only the Talos
admin identity and a pinned debug image.

The following command uses the current Trust Talos credentials and the
pinned maintenance image in Trust's [versions file](../../../../../clusters/trust/versions.yaml) as
`debug_image`. Keep the input stream open through command completion when
calling it from a non-interactive wrapper.

```sh
talosctl --endpoints 10.10.0.10 --nodes 10.10.0.10 debug --namespace cri \
  --args '/usr/sbin/chroot,/host,/usr/local/sbin/zfs,get,-r,compression,trust-data' \
  "$debug_image"
```

Both `trust-data` and `trust-data/recovery-check` reported
`compression=on` with source `default`. Keep the OpenZFS default for these
experiments. At the next planned dataset creation, choose and explicitly
set the compression algorithm.

## Install ZFS LocalPV

Use the [Trust OpenTofu bootstrap runbook](../../../../../runbooks/trust-opentofu-bootstrap.md)
to enroll and verify the wrapped state key, prepare the private sibling
state checkout, review the infrastructure plan, and install ZFS LocalPV
v2.11.2.

On 2026-11-19, the operator ran the first live `tofu-plan`. It showed
`3 to add, 0 to change, 0 to destroy`. The additions were the
`openebs-zfs` namespace, the `zfs-localpv` Helm release at v2.11.2 on
`trust-cp1`, and the non-default `trust-zfs-rehearsal` StorageClass.
The class targets `trust-data` with native ZFS datasets,
`WaitForFirstConsumer`, and the rehearsal's `Delete` reclaim policy.

The first apply created the `openebs-zfs` namespace. Helm timed out
waiting for the controller because `trust-cp1` has the
`node-role.kubernetes.io/control-plane:NoSchedule` taint. Helm's atomic
cleanup removed the release workloads. A subsequent YubiKey recovery
failed during state persistence, and OpenTofu retained `errored.tfstate`
on tmpfs. Recover that state before retrying. The Trust node patch
removes the control-plane scheduling taint through Talos so `trust-cp1`
can run workloads as a single-node cluster. The bootstrap runbook
covers previewing and applying the patch to the installed node.

On 2026-11-19, the operator recovered the encrypted emergency snapshot
into the Trust state checkout. The Talos scheduling preview showed only
the removal of the control-plane taint. Talos applied the patch without
a reboot. The subsequent node check and OpenTofu plan passed, with
`2 to add, 0 to change, 0 to destroy`. OpenTofu recognized the existing
`openebs-zfs` namespace, then installed ZFS LocalPV v2.11.2 and created
`trust-zfs-rehearsal`.

The operator verified the encrypted Trust state envelope at serial 3
and committed it locally in the private sibling checkout (`41c016f`).
A fresh OpenTofu plan read the state and reported no changes.

## Verify LocalPV persistence and reclamation

On 2026-11-19, a disposable 1 GiB claim using
`trust-zfs-rehearsal` was provisioned on `trust-cp1`. The writer
stored a fixture and a replacement pod read the same bytes through
the same claim.

A Talos debug check confirmed that the backing dataset under
`trust-data` was a ZFS filesystem with `encryption=aes-256-gcm`,
`encryptionroot=trust-data`, and `compression=on` from the OpenZFS
default. Deleting the reader and the claim reclaimed the Kubernetes
PV. A follow-up Talos debug listing confirmed that LocalPV removed
the matching ZFS dataset and that the pool and recovery fixture
remained present. The test namespace was deleted.

## Prepare OpenBao's production storage

The Trust infrastructure root defines `trust-zfs-retain` as a
non-default LocalPV StorageClass for persistent data. It uses ZFS
filesystems on `trust-data`, inherits its encryption, explicitly sets
`compression=lz4`, and retains the backing volume when the claim is
deleted. Follow the [production retention rehearsal](../../../../../runbooks/trust-opentofu-bootstrap.md#5-verify-the-production-retention-policy)
before pointing OpenBao at the class.

On 2026-11-19, the operator reviewed the OpenTofu plan for
`trust-zfs-retain` and applied it on Trust. The plan and apply each
reported a single addition with zero changes or deletions. The operator
published the updated encrypted state and the local state backup ignore
rule in the private sibling checkout.

A disposable 1 GiB claim using `trust-zfs-retain` bound on `trust-cp1`.
Its consumer wrote and read back a fixture. Talos debug confirmed the
backing dataset used `aes-256-gcm` under the `trust-data` encryption
root and reported `compression=lz4` with source `local`.

Deleting the consumer and claim moved the PV to `Released` while the
matching ZFS dataset remained present. For cleanup, the operator
changed only the released scratch PV's policy to `Delete`. CSI reclaimed
that PV and Talos debug confirmed its dataset was gone. The
`trust-data` pool and recovery fixture remained present, and the test
namespace was deleted.

## Next milestone: first Backup KMS boot

- [x] **Verified (2026-11-22):** [Trust workload secret delivery](../../../../../docs/installation/trust-workload-secrets.md) synced the allowed OpenBao KV entry, received HTTP 403 on the neighboring entry, and recreated the allowed Kubernetes Secret after deletion.
- [x] **Verified (2026-11-22):** [Zot on Trust](../../../../../docs/installation/trust-zot.md) serves the published ARM64 KMS adapter. Trust pulled the image anonymously by digest and imported the adapter before and after a Zot pod replacement.
- The adapter core passed a local TLS gRPC round trip with disposable OpenBao 2.7.3, including node binding, key rotation, and backend failure.
- [x] **Deployed:** The [Trust-hosted Talos KMS adapter for Backup](../../../../../docs/installation/trust-talos-kms.md) applied as one new Helm release. The `talos-backup` Deployment rolled out and MetalLB assigned `10.10.0.202:443`. The follow-up plan showed no changes and [encrypted workload state serial 10 was published](https://github.com/simlun-ai/homelab-opentofu-state/commit/66c6160). See the encrypted cold-boot result below.
- [x] **Verified (2026-11-28):** [Backup’s first encrypted cold boot](../../../../../docs/installation/03-backup.md#first-encrypted-boot) reached `10.10.0.15` from the installed OS mirror. Both `STATE` and `EPHEMERAL` were ready with LUKS2 using the configured Trust KMS endpoint.
- [x] **Verified (2026-11-28):** [Trust certificate publication](../../../../../docs/installation/trust-cert-manager.md#cross-cluster-certificate-delivery) advanced the OpenBao KV entry from version 1 to 2 after cert-manager reissued a staging certificate. Garage delivery remains part of the Backup rollout.
- [x] **Verified (2026-12-11):** After the Trust recovery exercise, [Backup cold-booted and unlocked both encrypted system volumes](../../../../../docs/installation/03-backup.md#verify-backup-kms-after-trust-recovery) through the recovered adapter. Backup Kubernetes bootstrap follows.

- [ ] Evaluate Talos [`RegistryMirrorConfig`](https://docs.siderolabs.com/talos/v1.14/configure-your-talos-cluster/images-container-runtime/pull-through-cache), including upstream selection, pre-seeding, fallback and Trust bootstrap recovery. Decide whether Backup, Pi, and Metal share Trust's Zot or run cluster-local instances based on storage and outage requirements.

## Install the Trust ZFS key on the Pi verification

On 2026-11-17, the operator ran `zfs-key-install` on `trust-cp1`. The receiver
confirmed the destination was on encrypted `EPHEMERAL` before recovering the
wrapped ZFS key. Delivery verified the root-owned `0600` file at
`/var/lib/trust-zfs/keys/data.key`, and the temporary namespace was deleted.

## Create the encrypted Trust data mirror verification

`zpool status -P trust-data` showed `mirror-0` and both `-part1`
members `ONLINE`, with zero read, write, and checksum errors.
`zfs get encryption,encryptionroot,keyformat,keylocation,keystatus,mountpoint trust-data`
showed `aes-256-gcm`, encryption root `trust-data`, raw key format,
the expected file URI, `keystatus=available`, and `mountpoint=none`.
The temporary namespace was deleted.

## Verify Trust data storage after a reboot verification

On 2026-11-18, after rebooting into the ZFS-enabled EFI entry, `trust-cp1`
returned to `Ready`. The status check ran before any manual key load.
`trust-data` and both ATA mirror members were `ONLINE` with zero read,
write, and checksum errors. ZFS reported `keystatus=available` with the
local key URI and `mountpoint=none`, confirming automatic import and
local key loading for this configuration. The temporary namespace was
deleted.
