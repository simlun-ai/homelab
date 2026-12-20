"""Import the selected R2 snapshot into the rebuilt Trust OpenBao instance."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cluster_clients
import trust_clients
import trust_openbao as trust  # noqa: E402
import trust_openbao_kms as kms
from homelab.secret_inventory import TransitCheck, load_inventory
from homelab.talos import config

HOLD_LABEL = "homelab.simlun.se/openbao-restore"
OLD_VOLUME = "pvc-587ad968-6542-4a8c-92ae-70dd09902cb6"
RAFT_CLAIM = "data-openbao-0"


def run(
    argv: list[str],
    stage: str,
    *,
    data: bytes | None = None,
    fd: int | None = None,
    codes: tuple[int, ...] = (0,),
    timeout: int = 30,
) -> bytes:
    try:
        result = subprocess.run(
            argv,
            input=data,
            capture_output=True,
            timeout=timeout,
            pass_fds=() if fd is None else (fd,),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError(f"{stage} failed.") from None
    if result.returncode not in codes:
        raise RuntimeError(f"{stage} failed with exit code {result.returncode}.")
    return result.stdout


def restic_reader(unwrap: str) -> tuple[list[str], bytes]:
    secrets: dict[str, bytes] = {}
    with trust.secrets.hsm_progress_terminal() as tty:
        repository = trust.recover_repository(unwrap, tty)
        for name in ("r2-reader", "restic-password"):
            record, key_id = trust.BACKUP_RECORDS[name]
            trust.secrets.require_private_repository(record=record)
            print(f"Touch the YubiKey to recover {name}.", flush=True)
            secrets[name] = trust.secrets.recover_bundle(
                unwrap, record=record, key_id=key_id, stderr=tty
            )
    reader = json.loads(secrets["r2-reader"])
    fields = (
        repository.encode(),
        reader["access-key-id"].encode(),
        reader["secret-access-key"].encode(),
        secrets["restic-password"].rstrip(b"\n"),
    )
    if any(not field or b"\n" in field or b"\r" in field for field in fields):
        raise ValueError("Invalid R2 recovery input.")
    image = json.loads(
        (trust_clients.SCOPE / "tofu-workload/openbao-jobs-tools.json").read_text()
    )["restic"]["image"]
    argv = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--read-only",
        "--pull=never",
        "--entrypoint",
        "/bin/sh",
        image,
        "-ec",
        "for name in RESTIC_REPOSITORY AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY RESTIC_PASSWORD; do "
        'IFS= read -r "$name"; export "$name"; done; '
        'exec restic --no-cache --no-lock -o s3.region=auto "$@"',
        "restic",
    ]
    return argv, b"\n".join(fields) + b"\n"


def download(
    unwrap: str,
    version: str,
    snapshot: str | None,
    expected_digest: str | None = None,
    expected_created_at: int | None = None,
) -> tuple[str, bytes]:
    argv, credentials = restic_reader(unwrap)

    def restic(*args: str) -> bytes:
        return run(
            [*argv, *args],
            f"Read-only restic {args[0]}",
            data=credentials,
            timeout=120,
        )

    selector = (
        (snapshot,)
        if snapshot
        else (
            "--host",
            "trust-openbao",
            "--tag",
            "trust-openbao-complete",
            "--latest",
            "1",
        )
    )
    rows = json.loads(restic("snapshots", "--json", *selector))
    if not isinstance(rows, list):
        raise ValueError("Expected one completed Trust backup.")
    candidates = cast(list[object], rows)
    if len(candidates) != 1:
        raise ValueError("Expected one completed Trust backup.")
    row = candidates[0]
    if not isinstance(row, dict):
        raise ValueError("Expected a Trust backup receipt.")
    receipt = cast(dict[str, object], row)
    selected = receipt.get("id")
    tags = receipt.get("tags")
    if not (
        isinstance(selected, str)
        and re.fullmatch(r"[a-f0-9]{64}", selected)
        and (snapshot is None or selected == snapshot)
        and receipt.get("hostname") == "trust-openbao"
        and isinstance(tags, list)
        and "trust-openbao-complete" in cast(list[object], tags)
    ):
        raise ValueError("Snapshot does not match a completed Trust backup.")
    snapshot = selected
    metadata = json.loads(restic("dump", snapshot, "/metadata.json"))
    match metadata:
        case {
            "created_at": int(created_at),
            "sha256": str(digest),
            "openbao_version": str(source),
        } if (
            type(created_at) is int
            and 0 < created_at <= time.time()
            and re.fullmatch(r"[a-f0-9]{64}", digest)
            and source.removeprefix("v") == version
            and (expected_digest is None or digest == expected_digest)
            and (expected_created_at is None or created_at == expected_created_at)
        ):
            pass
        case _:
            raise ValueError(
                "Snapshot metadata differs from the receipt or target version."
            )
    raft = restic("dump", snapshot, "/raft.snap")
    if hashlib.sha256(raft).hexdigest() != digest:
        raise ValueError("Raft snapshot SHA-256 mismatch.")
    print(
        f"Verified R2 snapshot {snapshot} sha256={digest} "
        f"created_at={created_at} OpenBao={version}.",
        flush=True,
    )
    return snapshot, raft


def kube_json(kube: list[str], fd: int, *args: str) -> Any:
    return json.loads(run([*kube, *args, "-o", "json"], "Kubernetes lookup", fd=fd))


def target(kube: list[str], fd: int) -> tuple[str, dict[str, str]]:
    claim = kube_json(kube, fd, "-n", "openbao", "get", "pvc", RAFT_CLAIM)
    volume = claim["spec"].get("volumeName")
    if (
        not isinstance(volume, str)
        or not re.fullmatch(r"pvc-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", volume)
        or volume == OLD_VOLUME
    ):
        raise ValueError("Expected a new provisioned production Raft PV.")
    pv = kube_json(kube, fd, "get", "pv", volume)["spec"]
    pod = kube_json(kube, fd, "-n", "openbao", "get", "pod", "openbao-0")
    if (
        claim["status"]["phase"] != "Bound"
        or pv["claimRef"]["uid"] != claim["metadata"]["uid"]
        or pv["storageClassName"] != "trust-zfs-retain"
        or pv["persistentVolumeReclaimPolicy"] != "Retain"
        or pv["csi"]["driver"] != "zfs.csi.openebs.io"
        or pv["csi"]["volumeHandle"] != volume
        or pv["csi"]["volumeAttributes"]["openebs.io/poolname"] != "trust-data"
        or pod["spec"]["nodeName"] != "trust-cp1"
        or not any(
            entry["name"] == "data"
            and entry.get("persistentVolumeClaim", {}).get("claimName") == RAFT_CLAIM
            for entry in pod["spec"]["volumes"]
        )
    ):
        raise ValueError(
            "The production pod does not use the selected fresh Raft volume."
        )
    return volume, dict(pod["metadata"]["labels"])


def hold_workloads(kube: list[str], fd: int, labels: dict[str, str]) -> None:
    for namespace, name in (
        ("openbao", "openbao-backup"),
        ("openbao-restore", "openbao-restore"),
    ):
        run(
            [
                *kube,
                "-n",
                namespace,
                "patch",
                "cronjob",
                name,
                "--type=merge",
                "-p",
                '{"spec":{"suspend":true}}',
            ],
            f"Suspend {namespace}/{name}",
            fd=fd,
        )
        job = kube_json(kube, fd, "-n", namespace, "get", "cronjob", name)
        if job["spec"]["suspend"] is not True or job.get("status", {}).get("active"):
            raise ValueError(f"Wait for active jobs in {namespace}/{name} to finish.")

    services = kube_json(kube, fd, "-n", "openbao", "get", "services")["items"]
    held: set[str] = set()
    for service in services:
        selector = service["spec"].get("selector", {})
        if not selector or not all(
            (key == HOLD_LABEL and value == "hold") or labels.get(key) == value
            for key, value in selector.items()
        ):
            continue
        name = service["metadata"]["name"]
        patch = json.dumps({"spec": {"selector": {HOLD_LABEL: "hold"}}})
        run(
            [
                *kube,
                "-n",
                "openbao",
                "patch",
                "service",
                name,
                "--type=merge",
                "-p",
                patch,
            ],
            f"Hold service {name}",
            fd=fd,
        )
        held.add(name)
        print(f"Held service openbao/{name}.", flush=True)
    if not {"openbao", "openbao-https"} <= held:
        raise ValueError("Could not hold both production OpenBao Services.")

    for _ in range(15):
        slices = kube_json(kube, fd, "-n", "openbao", "get", "endpointslices")["items"]
        if not any(
            item["metadata"]["labels"].get("kubernetes.io/service-name") in held
            and item.get("endpoints")
            for item in slices
        ):
            return
        time.sleep(2)
    raise ValueError("OpenBao Services still have endpoints.")


def restore(kube: list[str], fd: int, version: str, snapshot: str, raft: bytes) -> None:
    command = [*kube, "-n", "openbao", "exec", "pod/openbao-0", "-c", "openbao"]
    tls = trust.TLS_OPTIONS
    state = json.loads(
        run(
            [*command, "--", "bao", "status", "-format=json", *tls],
            "Read production OpenBao status",
            fd=fd,
            codes=(2,),
        )
    )
    if (
        state["initialized"] is not False
        or state["sealed"] is not True
        or state["version"].removeprefix("v") != version
        or state["type"] != "shamir"
    ):
        raise ValueError(
            "Expected a sealed, uninitialized Shamir target at the pinned version."
        )
    volume, labels = target(kube, fd)
    if HOLD_LABEL in labels:
        raise ValueError("The OpenBao pod carries the Service hold label.")
    run(
        [
            *command,
            "--",
            "sh",
            "-ec",
            'test "${TMPDIR:-}" = /tmp && test -w /tmp && '
            'test "$(stat -f -c %T /tmp)" = tmpfs',
        ],
        "Check OpenBao pod tmpfs",
        fd=fd,
    )
    with (
        open("/dev/tty", encoding="utf-8") as terminal,
        open("/dev/tty", "w", encoding="utf-8") as prompt,
    ):
        print(
            f"Restore {snapshot} into fresh Raft PV {volume}? Type yes: ",
            end="",
            file=prompt,
            flush=True,
        )
        if terminal.readline().strip() != "yes":
            raise ValueError("Restore confirmation was not given.")
    if target(kube, fd) != (volume, labels):
        raise ValueError("The production Raft target changed during confirmation.")
    hold_workloads(kube, fd, labels)
    print(f"Initializing fresh production Raft volume {volume}.", flush=True)
    share, token = trust.parse_initialization(
        run(
            [
                *command,
                "--",
                "bao",
                "operator",
                "init",
                "-format=json",
                "-key-shares=1",
                "-key-threshold=1",
                "-non-interactive",
                *tls,
            ],
            "Initialize the fresh Raft target",
            fd=fd,
            timeout=120,
        )
    )
    run(
        [*command, "-i", "--", "bao", "write", "-format=json", *tls, "sys/unseal", "-"],
        "Temporarily unseal the fresh Raft target",
        fd=fd,
        data=json.dumps({"key": share.decode("ascii")}).encode(),
    )
    run(
        [
            *command,
            "-i",
            "--",
            "sh",
            "-ec",
            """
umask 077
IFS= read -r BAO_TOKEN
export BAO_TOKEN
file=$(mktemp /tmp/openbao-restore.XXXXXX)
trap 'rm -f -- "$file"' EXIT
cat >"$file"
bao operator raft snapshot restore -force "$@" "$file"
""",
            "restore",
            *tls,
        ],
        "Import the Raft snapshot",
        fd=fd,
        data=token + b"\n" + raft,
        timeout=300,
    )
    for _ in range(30):
        try:
            if trust.status(command, fd) == (True, True):
                return
        except (ValueError, subprocess.TimeoutExpired):
            pass
        time.sleep(2)
    raise ValueError("Restored production OpenBao did not become sealed.")


def recovery_checks(unwrap: str) -> dict[TransitCheck, str]:
    # OpenBao declaration: secrets/openbao/transit/talos-backup.yaml
    checks = {
        check: kms.recover_check(check, unwrap)
        for check in load_inventory().kms_checks()
    }
    if not checks:
        raise trust.secrets.PreflightError("No Talos Transit recovery checks declared.")
    return checks


def verify(kube: list[str], fd: int, unwrap: str) -> None:
    checks = recovery_checks(unwrap)
    with trust.secrets.hsm_progress_terminal() as tty:
        token = trust.bootstrap_token(unwrap, tty)
    command = [
        *kube,
        "-n",
        "openbao",
        "exec",
        "-i",
        "pod/openbao-0",
        "-c",
        "openbao",
        "--",
        "sh",
        "-ec",
    ]
    run(
        [
            *command,
            """
IFS= read -r BAO_TOKEN
export BAO_TOKEN
bao token lookup "$@" >/dev/null
# OpenBao declaration: secrets/openbao/workload-kv/trust/zot/publisher-password.yaml
bao read "$@" workload-kv/data/trust/zot/publisher-password >/dev/null
""",
            "verify",
            *trust.TLS_OPTIONS,
        ],
        "Verify restored OpenBao bootstrap token and Zot secret",
        data=token + b"\n",
        fd=fd,
        timeout=45,
    )
    print("PASS: Restored bootstrap token and Zot publisher secret verified.")
    for check, ciphertext in checks.items():
        label = f"transit/{check.name} v{check.version}"
        run(
            [
                *command,
                """
IFS= read -r BAO_TOKEN
export BAO_TOKEN
name=$1
expected=$2
shift 2
recovered=$(bao write "$@" -field=plaintext "transit/decrypt/$name" ciphertext=-)
test "$recovered" = "$expected"
""",
                "verify-transit",
                check.name,
                kms.check_message(check),
                *trust.TLS_OPTIONS,
            ],
            f"Decrypt saved test ciphertext for {label}",
            data=token + b"\n" + ciphertext.encode("ascii"),
            fd=fd,
            timeout=45,
        )
        print(f"PASS: Restored {label} decrypted its saved test ciphertext.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "production", "verify"))
    parser.add_argument(
        "--snapshot", default=os.environ.get("OPENBAO_RESTORE_SNAPSHOT") or None
    )
    parser.add_argument("--sha256")
    parser.add_argument("--created-at", type=int)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    if not all(
        value is None or re.fullmatch(r"[a-f0-9]{64}", value)
        for value in (args.snapshot, args.sha256)
    ):
        parser.error("Specify a full restic snapshot ID and SHA-256.")
    try:
        trust.secrets.harden()
        unwrap = trust.secrets.executable(
            Path(sys.executable).with_name("homelab-unwrap"), "homelab-unwrap"
        )
        version = json.loads(
            (trust_clients.SCOPE / "tofu-workload/openbao.json").read_text()
        )["app_version"]
        selected = None
        if args.action != "verify":
            selected = download(
                unwrap, version, args.snapshot, args.sha256, args.created_at
            )
            if args.action == "plan":
                return 0
            # Stop before initializing Raft if independent evidence is unavailable.
            recovery_checks(unwrap)
        kubeconfig = cluster_clients.get_kubeconfig("trust", args.ram_root)
        kubectl = trust.secrets.executable(
            trust_clients.SCOPE / "bin/kubectl", "kubectl"
        )
        with config.memory_file(kubeconfig) as fd:
            kube = [kubectl, "--kubeconfig", f"/proc/self/fd/{fd}"]
            if selected is None:
                verify(kube, fd, unwrap)
                return 0
            snapshot, raft = selected
            restore(kube, fd, version, snapshot, raft)
        print(f"PASS: production Raft restored from {snapshot}, sealed=true.")
    except trust.secrets.PreflightError as exc:
        print(f"Recovery preflight failed. {exc}", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        # Never display command output, which may contain temporary credentials.
        if type(exc) in (RuntimeError, ValueError):
            print(f"Production restore stopped. {exc}", file=sys.stderr)
        else:
            print(
                "Production restore stopped while reading recovery inputs.",
                file=sys.stderr,
            )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
