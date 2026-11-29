"""Import the selected R2 snapshot into the rebuilt Trust OpenBao instance."""

import argparse
import getpass
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "scripts"))
import trust_openbao as trust  # noqa: E402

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


def restic_reader() -> tuple[list[str], bytes]:
    repository = os.environ.get("R2_REPOSITORY") or getpass.getpass(
        "Private R2 repository URL: "
    )
    if not re.fullmatch(
        r"s3:https://[a-f0-9]{32}(?:\.eu)?\.r2\.cloudflarestorage\.com/"
        r"[a-z0-9-]+(?:/[A-Za-z0-9_-]+)+",
        repository,
    ):
        raise ValueError("Expected the existing private R2 restic repository URL.")
    unwrap = trust.secrets.executable(
        Path(sys.executable).with_name("homelab-unwrap"), "homelab-unwrap"
    )
    secrets: dict[str, bytes] = {}
    with trust.secrets.hsm_progress_terminal() as tty:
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
        (ROOT / "clusters/trust/tofu-workload/openbao-jobs-tools.json").read_text()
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


def download(snapshot: str, digest: str, created_at: int, version: str) -> bytes:
    argv, credentials = restic_reader()

    def restic(*args: str) -> bytes:
        return run(
            [*argv, *args],
            f"Read-only restic {args[0]}",
            data=credentials,
            timeout=120,
        )

    rows = json.loads(restic("snapshots", "--json", snapshot))
    if (
        len(rows) != 1
        or rows[0]["id"] != snapshot
        or rows[0]["hostname"] != "trust-openbao"
        or "trust-openbao-complete" not in rows[0]["tags"]
    ):
        raise ValueError("Snapshot does not match the completed Trust backup receipt.")
    metadata = json.loads(restic("dump", snapshot, "/metadata.json"))
    if (
        metadata["created_at"] != created_at
        or metadata["sha256"] != digest
        or metadata["openbao_version"].removeprefix("v") != version
    ):
        raise ValueError(
            "Snapshot metadata differs from the receipt or target version."
        )
    raft = restic("dump", snapshot, "/raft.snap")
    if hashlib.sha256(raft).hexdigest() != digest:
        raise ValueError("Raft snapshot SHA-256 mismatch.")
    print(
        f"Verified R2 snapshot {snapshot} sha256={digest} OpenBao={version}.",
        flush=True,
    )
    return raft


def kube_json(kube: list[str], fd: int, *args: str) -> Any:
    return json.loads(run([*kube, *args, "-o", "json"], "Kubernetes lookup", fd=fd))


def target(kube: list[str], fd: int, volume: str) -> dict[str, str]:
    claim = kube_json(kube, fd, "-n", "openbao", "get", "pvc", RAFT_CLAIM)
    pv = kube_json(kube, fd, "get", "pv", volume)["spec"]
    pod = kube_json(kube, fd, "-n", "openbao", "get", "pod", "openbao-0")
    if (
        claim["status"]["phase"] != "Bound"
        or claim["spec"]["volumeName"] != volume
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
    return dict(pod["metadata"]["labels"])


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
    held = set()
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


def restore(kube: list[str], fd: int, volume: str, version: str, raft: bytes) -> None:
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
    labels = target(kube, fd, volume)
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--created-at", required=True, type=int)
    parser.add_argument("--fresh-volume", required=True)
    args = parser.parse_args()
    if not all(
        re.fullmatch(r"[a-f0-9]{64}", value) for value in (args.snapshot, args.sha256)
    ):
        parser.error("Specify a full restic snapshot ID and SHA-256.")
    if (
        not re.fullmatch(r"pvc-[0-9a-f-]{36}", args.fresh_volume)
        or args.fresh_volume == OLD_VOLUME
    ):
        parser.error("Specify the new provisioned Raft PV name.")
    try:
        trust.secrets.harden()
        version = json.loads(
            (ROOT / "clusters/trust/tofu-workload/openbao.json").read_text()
        )["app_version"]
        raft = download(args.snapshot, args.sha256, args.created_at, version)
        kubeconfig = trust.tofu.get_kubeconfig(Path("/dev/shm"))
        kubectl = trust.secrets.executable(trust.tofu.SCOPE / "bin/kubectl", "kubectl")
        with trust.tofu.recovery.config.memory_file(kubeconfig) as fd:
            kube = [kubectl, "--kubeconfig", f"/proc/self/fd/{fd}"]
            restore(kube, fd, args.fresh_volume, version, raft)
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
    print(f"PASS: production Raft restored from {args.snapshot}, sealed=true.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
