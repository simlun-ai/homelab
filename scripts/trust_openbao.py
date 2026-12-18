"""Initialize and unseal the staged Trust OpenBao server through Kubernetes exec."""

import argparse
import base64
import getpass
import hmac
import json
import os
import re
import subprocess
import sys
import time
from functools import partial
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cluster_clients
import tofu_key  # noqa: E402
import trust_certificates  # noqa: E402
import trust_clients  # noqa: E402
import trust_eso  # noqa: E402
from homelab import openbao, openbao_inventory
from homelab.secret_inventory import load_inventory
from homelab.secret_references import DECLARATION_COMMENT
from homelab.talos import config

secrets = trust_clients.secrets
RECORDS = trust_clients.ROOT / "secrets/wrapped"
UNSEAL = (
    RECORDS / "trust-openbao-unseal-share-1-r1.json",
    "homelab/v1/trust/openbao-unseal/share-1/r1",
)
ROOT_TOKEN = (
    RECORDS / "trust-openbao-initial-root-token-r1.json",
    "homelab/v1/trust/openbao-bootstrap/initial-root-token/r1",
)
TLS_OPTIONS = (
    "-address=https://127.0.0.1:8200",
    "-tls-server-name=bao.k8s-aux.simlun.se",
    "-tls-skip-verify=false",
    "-disable-redirects",
)


RESTORE_TLS_OPTIONS = tuple(
    "-ca-cert=/openbao/tls/ca.crt" if option.startswith("-tls-server-name=") else option
    for option in TLS_OPTIONS
)
BACKUP_RECORDS = {
    name: (
        RECORDS / f"trust-openbao-{name}-r1.json",
        f"homelab/v1/trust/openbao-backup/{name}/r1",
    )
    for name in ("restic-password", "r2-writer", "r2-reader")
}
R2_REPOSITORY_RECORD = (
    RECORDS / "trust-openbao-r2-repository-r1.json",
    "homelab/v1/trust/openbao-backup/r2-repository/r1",
)
R2_BUCKET = r"s3:https://[a-f0-9]{32}(?:\.eu)?\.r2\.cloudflarestorage\.com/[a-z0-9-]+"


def repository_locator(value: str) -> str:
    if not re.fullmatch(R2_BUCKET + r"(?:/[A-Za-z0-9_-]+)+", value):
        raise secrets.PreflightError(
            "Use the complete private R2 restic repository URL."
        )
    return value


def recover_repository(unwrap: str, tty: int) -> str:
    record, key_id = R2_REPOSITORY_RECORD
    if not os.path.lexists(record) and (legacy := os.environ.get("R2_REPOSITORY")):
        return repository_locator(legacy)
    secrets.require_private_repository(record=record)
    if not record.is_file() or record.is_symlink():
        raise secrets.PreflightError(
            "Enroll or recover the wrapped Trust R2 locator first."
        )
    print("Touch the YubiKey to recover the R2 repository locator.", flush=True)
    value = secrets.recover_bundle(unwrap, record=record, key_id=key_id, stderr=tty)
    return repository_locator(value.decode("ascii"))


def enroll_repository(value: str, tty: int) -> None:
    locator = repository_locator(value)
    path, key_id = R2_REPOSITORY_RECORD
    secrets.require_private_repository(record=path)
    bin_dir = Path(sys.executable).parent
    unwrap = secrets.executable(bin_dir / "homelab-unwrap", "homelab-unwrap")
    plaintext = locator.encode("ascii")
    if not os.path.lexists(path):
        wrap = secrets.executable(bin_dir / "homelab-wrap", "homelab-wrap")
        print("Touch the YubiKey to wrap the R2 repository locator.", flush=True)
        secrets.wrap_bundle(plaintext, wrap, record=path, key_id=key_id, stderr=tty)
    print("Touch the YubiKey to verify the wrapped R2 repository locator.", flush=True)
    recovered = secrets.recover_bundle(unwrap, record=path, key_id=key_id, stderr=tty)
    if not hmac.compare_digest(plaintext, recovered):
        raise secrets.PreflightError(
            "The existing wrapped R2 locator differs from the input."
        )
    print(f"PASS: verified {path.name}.", flush=True)


def restart(kube: list[str], fd: int) -> None:
    base = [*kube, "-n", "openbao"]

    def get(resource: str) -> dict[str, Any]:
        result = subprocess.run(
            [*base, "get", resource, "--ignore-not-found", "-o", "json"],
            pass_fds=(fd,),
            stdout=subprocess.PIPE,
            check=True,
            timeout=15,
        )
        return cast(dict[str, Any], json.loads(result.stdout)) if result.stdout else {}

    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        sts = get("statefulset/openbao")
        sts_status = sts.get("status", {})
        revision = sts_status.get("updateRevision")
        template = sts.get("spec", {}).get("template", {})
        checksum = (
            template.get("metadata", {})
            .get("annotations", {})
            .get("openbao.hashicorp.com/config-checksum")
        )
        observed = sts_status.get("observedGeneration") == sts.get("metadata", {}).get(
            "generation"
        )
        if revision and checksum and observed:
            break
        time.sleep(3)
    else:
        print(
            "Timed out waiting for the OpenBao StatefulSet template.", file=sys.stderr
        )
        raise TimeoutError

    pod = get("pod/openbao-0")
    metadata = pod.get("metadata", {})
    previous_uid = metadata.get("uid")
    if previous_uid and not metadata.get("deletionTimestamp"):
        # Delete only the pod we inspected, even if another restart races us.
        options = {
            "apiVersion": "v1",
            "kind": "DeleteOptions",
            "preconditions": {"uid": previous_uid},
        }
        subprocess.run(
            [
                *kube,
                "delete",
                "--raw",
                "/api/v1/namespaces/openbao/pods/openbao-0",
                "-f",
                "-",
            ],
            input=json.dumps(options).encode(),
            pass_fds=(fd,),
            stdout=subprocess.DEVNULL,
            check=True,
            timeout=30,
        )
        print("Requested graceful replacement of OpenBao pod openbao-0.", flush=True)

    while time.monotonic() < deadline:
        pod = get("pod/openbao-0")
        metadata = pod.get("metadata", {})
        uid = metadata.get("uid")
        labels = metadata.get("labels", {})
        annotations = metadata.get("annotations", {})
        containers = pod.get("status", {}).get("containerStatuses", [])
        if (
            uid
            and uid != previous_uid
            and not metadata.get("deletionTimestamp")
            and labels.get("controller-revision-hash") == revision
            and annotations.get("openbao.hashicorp.com/config-checksum") == checksum
            and any(
                container["name"] == "openbao" and "running" in container["state"]
                for container in containers
            )
        ):
            print(f"OpenBao replacement is running at revision {revision}.", flush=True)
            return
        time.sleep(3)
    print("Timed out waiting for the OpenBao replacement container.", file=sys.stderr)
    raise TimeoutError


def status(
    command: list[str], fd: int, tls_options: tuple[str, ...] = TLS_OPTIONS
) -> tuple[bool, bool]:
    result = subprocess.run(
        [
            *command,
            "--",
            "bao",
            "status",
            "-format=json",
            "-non-interactive",
            *tls_options,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        pass_fds=(fd,),
        timeout=30,
        check=False,
    )
    if result.returncode not in (0, 2):
        raise ValueError("Could not read OpenBao status over verified TLS")
    data: object = json.loads(result.stdout)
    match data:
        case {
            "type": "shamir",
            "initialized": bool(initialized),
            "sealed": bool(sealed),
        }:
            if (result.returncode == 2) == sealed:
                return initialized, sealed
        case _:
            pass
    raise ValueError("Unexpected OpenBao seal status")


def parse_initialization(raw: bytes) -> tuple[bytes, bytes]:
    data: object = json.loads(raw)
    match data:
        case {
            "unseal_keys_b64": [str(share)],
            "unseal_shares": 1,
            "unseal_threshold": 1,
            "root_token": str(token),
        }:
            decoded = base64.b64decode(share, validate=True)
            if (
                decoded
                and len(token) <= 1024
                and token
                and all("!" <= c <= "~" for c in token)
            ):
                return share.encode("ascii"), token.encode("ascii")
        case _:
            pass
    raise ValueError("Unexpected OpenBao initialization response")


def store_record(
    record: tuple[Path, str], value: bytes, wrap: str, unwrap: str, tty: int
) -> None:
    path, key_id = record
    while True:
        try:
            if not os.path.lexists(path):
                secrets.wrap_bundle(value, wrap, record=path, key_id=key_id, stderr=tty)
            recovered = secrets.recover_bundle(
                unwrap, record=path, key_id=key_id, stderr=tty
            )
        except (
            OSError,
            ValueError,
            RuntimeError,
            subprocess.SubprocessError,
            KeyboardInterrupt,
        ):
            print(
                f"Could not store or verify {path.name}. Correct the problem first.",
                file=sys.stderr,
            )
        else:
            if hmac.compare_digest(value, recovered):
                print(f"PASS: verified {path.name}.", flush=True)
                return
            print(
                f"{path.name} differs from the new credential. Check the record path.",
                file=sys.stderr,
            )
        with open("/dev/tty", encoding="utf-8") as terminal:
            print(
                "Press Enter to retry while the credentials are still in memory.",
                file=sys.stderr,
            )
            try:
                if not terminal.readline():
                    raise RuntimeError("Operator terminal closed")
            except KeyboardInterrupt:
                continue


def initialize(command: list[str], fd: int, wrap: str, unwrap: str, tty: int) -> None:
    if any(os.path.lexists(path) for path, _ in (UNSEAL, ROOT_TOKEN)):
        raise ValueError("A bootstrap record already exists")
    if status(command, fd) != (False, True):
        raise ValueError("OpenBao is already initialized")
    print(
        "Touch the YubiKey to verify your wrapped workload state key before initialization.",
        flush=True,
    )
    tofu_key.recover(unwrap, tofu_key.StateScope("trust", "workload"))
    args = [
        *command,
        "--",
        "bao",
        "operator",
        "init",
        "-format=json",
        "-key-shares=1",
        "-key-threshold=1",
        "-non-interactive",
        *TLS_OPTIONS,
    ]
    print(
        "Initializing Trust OpenBao. Keep this process running until both records verify.",
        flush=True,
    )
    share, token = parse_initialization(
        secrets.capture_bundle(args, timeout=120, pass_fds=(fd,))
    )
    store_record(UNSEAL, share, wrap, unwrap, tty)
    store_record(ROOT_TOKEN, token, wrap, unwrap, tty)
    print(
        "PASS: initialized OpenBao and independently verified both wrapped records.",
        flush=True,
    )


def unseal(
    command: list[str],
    fd: int,
    unwrap: str,
    tty: int,
    tls_options: tuple[str, ...] = TLS_OPTIONS,
) -> None:
    initialized, sealed = status(command, fd, tls_options)
    if not initialized:
        raise ValueError("OpenBao must be initialized before unsealing")
    if not sealed:
        print("PASS: OpenBao is already unsealed.", flush=True)
        return
    print("Touch the YubiKey to recover the OpenBao unseal share.", flush=True)
    path, key_id = UNSEAL
    share = secrets.recover_bundle(unwrap, record=path, key_id=key_id, stderr=tty)
    if not base64.b64decode(share, validate=True):
        raise ValueError("Empty unseal share")
    args = [
        *command,
        "-i",
        "--",
        "bao",
        "write",
        "-format=json",
        *tls_options,
        "sys/unseal",
        "-",
    ]
    subprocess.run(
        args,
        input=json.dumps({"key": share.decode("ascii")}).encode(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        pass_fds=(fd,),
        timeout=30,
        check=True,
    )
    if status(command, fd, tls_options) != (True, False):
        raise ValueError("OpenBao is still sealed")
    print("PASS: OpenBao is initialized and unsealed.", flush=True)


def restore_credentials(kubectl: list[str], fd: int, unwrap: str, tty: int) -> None:
    repository = recover_repository(unwrap, tty)
    wrapped: dict[str, bytes] = {}
    for name, (record, key_id) in BACKUP_RECORDS.items():
        secrets.require_private_repository(record=record)
        print(f"Touch the YubiKey to recover {name}.", flush=True)
        wrapped[name] = secrets.recover_bundle(
            unwrap, record=record, key_id=key_id, stderr=tty
        )
    for role, namespace, name in (
        ("writer", "openbao", "openbao-backup-r2"),
        ("reader", "openbao-restore", "openbao-restore-r2"),
    ):
        credential: object = json.loads(wrapped[f"r2-{role}"])
        match credential:
            case {"access-key-id": str(access), "secret-access-key": str(secret)} if (
                access and secret
            ):
                values = {
                    "access-key-id": access.encode(),
                    "secret-access-key": secret.encode(),
                    "password": wrapped["restic-password"],
                    "repository": repository.encode(),
                }
            case _:
                raise ValueError("Invalid wrapped R2 credentials")
        document = {
            "apiVersion": "v1",
            "kind": "Secret",
            "type": "Opaque",
            "metadata": {"name": name, "namespace": namespace},
            "data": {
                key: base64.b64encode(value).decode() for key, value in values.items()
            },
        }
        subprocess.run(
            [*kubectl, "apply", "--server-side", "-f", "-"],
            input=json.dumps(document).encode(),
            pass_fds=(fd,),
            check=True,
            timeout=30,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        print(f"Configured {namespace}/{name}.", flush=True)


def bootstrap_token(unwrap: str, tty: int) -> bytes:
    path, key_id = ROOT_TOKEN
    secrets.require_private_repository(record=path)
    print("Touch the YubiKey for the production OpenBao bootstrap token.", flush=True)
    return secrets.recover_bundle(unwrap, record=path, key_id=key_id, stderr=tty)


def operator_token(policy: str, **options: object) -> str:
    record, key_id = ROOT_TOKEN
    secrets.require_private_repository(record=record)
    unwrap = secrets.executable(
        Path(sys.executable).with_name("homelab-unwrap"), "homelab-unwrap"
    )
    print(
        "Touch the YubiKey to authorize a short-lived OpenBao token.", file=sys.stderr
    )
    with secrets.hsm_progress_terminal() as terminal:
        root = secrets.recover_bundle(
            unwrap, record=record, key_id=key_id, stderr=terminal
        )
    result = openbao.Client(root.decode("ascii")).request(
        "POST",
        "auth/token/create",
        {
            "ttl": "5m",
            "type": "batch",
            "no_default_policy": True,
            **options,
            "policies": [policy],
        },
    )
    match result:
        case {"auth": {"client_token": str() as token}} if token:
            return token
        case _:
            raise ValueError("OpenBao did not return a token")


def workload_policy_args() -> list[str]:
    """Public check and seed policies followed by the certificate publishers."""
    inventory = load_inventory()
    check, seed = openbao_inventory.policies(inventory)
    return [check, seed, *trust_certificates.policy_args(inventory)]


def configure_auth(
    command: list[str],
    fd: int,
    token: bytes,
    script: Path,
    *args: str,
) -> None:
    # Keep repository links out of the policy documents in shell heredocs.
    bootstrap = DECLARATION_COMMENT.sub("", script.read_text())
    subprocess.run(
        [*command, "-i", "--", "sh", "-ec", bootstrap, "bootstrap", *args],
        input=token + b"\n",
        pass_fds=(fd,),
        check=True,
        timeout=45,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def init_restic_repository(kube: list[str], fd: int) -> None:
    namespace = [*kube, "-n", "openbao"]
    name = "openbao-restic-init"
    manifest = subprocess.check_output(
        [
            *namespace,
            "create",
            "job",
            name,
            "--from=cronjob/openbao-backup",
            "--dry-run=client",
            "-o",
            "json",
        ],
        pass_fds=(fd,),
        timeout=30,
    )
    job = cast(dict[str, Any], json.loads(manifest))
    spec = job["spec"]
    pod = spec["template"]["spec"]
    pod["containers"][0]["args"] = ["init"]
    pod["initContainers"] = [c for c in pod["initContainers"] if c["name"] != "bao"]
    pod["containers"][0]["volumeMounts"] = [
        m for m in pod["containers"][0]["volumeMounts"] if m["name"] != "identity"
    ]
    pod["volumes"] = [v for v in pod["volumes"] if v["name"] != "identity"]
    spec["ttlSecondsAfterFinished"] = 86400
    subprocess.run(
        [*namespace, "create", "-f", "-"],
        input=json.dumps(job).encode(),
        pass_fds=(fd,),
        timeout=30,
        check=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=(
            "initialize",
            "unseal",
            "status",
            "restart",
            "restore-unseal",
            "restore-shell",
            "jobs-credentials",
            "jobs-repository-enroll",
            "jobs-repository-capture",
            "backup-init-repo",
            "backup-auth",
            "kms-auth",
            "secrets-bootstrap",
            "eso-preview",
        ),
    )
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    try:
        secrets.harden()
        os.umask(0o077)
        policy_args = (
            workload_policy_args() if args.action == "secrets-bootstrap" else []
        )
        if args.action == "jobs-repository-enroll":
            with open("/dev/tty", "w", encoding="utf-8") as tty:
                value = getpass.getpass("Private R2 bucket or restic URL: ", stream=tty)
                value = value.strip().rstrip("/")
                if value.startswith("https://"):
                    value = "s3:" + value
                if re.fullmatch(R2_BUCKET, value):
                    value += "/trust-openbao"
                enroll_repository(value, tty.fileno())
            return 0
        if args.action in ("initialize", "unseal", "restore-unseal"):
            for record, _ in (UNSEAL, ROOT_TOKEN):
                secrets.require_private_repository(record=record)
        kubectl = secrets.executable(trust_clients.SCOPE / "bin/kubectl", "kubectl")
        kubeconfig = cluster_clients.get_kubeconfig("trust", args.ram_root)
        with config.memory_file(kubeconfig) as fd:
            kube = [kubectl, "--kubeconfig", f"/proc/self/fd/{fd}"]
            if args.action == "jobs-repository-capture":
                encoded = secrets.capture_bundle(
                    [
                        *kube,
                        "-n",
                        "openbao-restore",
                        "get",
                        "secret",
                        "openbao-restore-r2",
                        "-o",
                        "jsonpath={.data.repository}",
                    ],
                    pass_fds=(fd,),
                    timeout=30,
                )
                value = base64.b64decode(encoded, validate=True).decode("ascii")
                with open("/dev/tty", "w", encoding="utf-8") as tty:
                    enroll_repository(value, tty.fileno())
                return 0
            if args.action == "restart":
                restart(kube, fd)
                return 0
            if args.action == "backup-init-repo":
                init_restic_repository(kube, fd)
                return 0
            restore = args.action in ("restore-unseal", "restore-shell")
            namespace = "openbao-restore" if restore else "openbao"
            command = [
                *kube,
                "-n",
                namespace,
                "exec",
                f"pod/{namespace}-0",
                "-c",
                "openbao",
            ]
            if args.action == "restore-shell":
                return subprocess.run(
                    [*command, "-it", "--", "/bin/sh"], pass_fds=(fd,), check=False
                ).returncode
            if args.action == "status":
                initialized, sealed = status(command, fd)
                print(f"Initialized: {initialized}. Sealed: {sealed}.", flush=True)
                return 0
            bin_dir = Path(sys.executable).parent
            unwrap = secrets.executable(bin_dir / "homelab-unwrap", "homelab-unwrap")
            with open("/dev/tty", "w", encoding="utf-8") as tty:
                if args.action == "initialize":
                    wrap = secrets.executable(bin_dir / "homelab-wrap", "homelab-wrap")
                    initialize(command, fd, wrap, unwrap, tty.fileno())
                elif args.action == "jobs-credentials":
                    restore_credentials(kube, fd, unwrap, tty.fileno())
                elif args.action == "backup-auth":
                    configure_auth(
                        command,
                        fd,
                        bootstrap_token(unwrap, tty.fileno()),
                        trust_clients.SCOPE
                        / "helm/charts/openbao-jobs/scripts/bootstrap-auth.sh",
                    )
                    print(
                        "Configured the production snapshot policy and Kubernetes login.",
                        flush=True,
                    )
                elif args.action == "kms-auth":
                    cluster = os.environ.get("KMS_CLUSTER", "")
                    if not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", cluster):
                        raise ValueError(
                            "Set KMS_CLUSTER to the registered cluster name"
                        )
                    configure_auth(
                        command,
                        fd,
                        bootstrap_token(unwrap, tty.fileno()),
                        trust_clients.SCOPE / "openbao-kms-bootstrap.sh",
                        cluster,
                    )
                    print(
                        f"Configured OpenBao Transit and Kubernetes login for {cluster}.",
                        flush=True,
                    )
                elif args.action in ("eso-preview", "secrets-bootstrap"):
                    token = bootstrap_token(unwrap, tty.fileno())
                    reader = trust_eso.Bao(command, fd, token)
                    if args.action == "eso-preview":
                        trust_eso.reconcile(reader)
                        return 0
                    bootstrap = partial(
                        configure_auth,
                        command,
                        fd,
                        token,
                        trust_clients.SCOPE / "openbao/bootstrap.sh",
                        *policy_args,
                    )
                    trust_eso.reconcile(reader, bootstrap=bootstrap)
                    print(
                        "Configured OpenBao workload KV and ESO access.",
                        flush=True,
                    )
                elif restore:
                    unseal(command, fd, unwrap, tty.fileno(), RESTORE_TLS_OPTIONS)
                else:
                    unseal(command, fd, unwrap, tty.fileno())
    except secrets.PreflightError as exc:
        print(f"Trust OpenBao preflight failed. {exc}", file=sys.stderr)
        return 1
    except (
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
        KeyError,
        KeyboardInterrupt,
    ):
        print(
            "Trust OpenBao operation stopped. Check status and the runbook before retrying.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
