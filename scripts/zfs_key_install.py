"""Deliver an enrolled ZFS key over authenticated Kubernetes exec."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup_talos_install as backup  # noqa: E402
import zfs_key  # noqa: E402
from homelab.talos import authority, config, credentials, maintenance  # noqa: E402
from homelab.talos import bootstrap as secrets  # noqa: E402

NODE_ADDRESSES = {"trust": "10.10.0.10", "backup": backup.NODE}
RECEIVER = Path(__file__).with_name("zfs_key_receiver.py")


def deliver(
    scope: str,
    kubectl: str,
    kubeconfig: bytes,
    unwrap: str,
    image: str,
    key: zfs_key.ZFSKeyRecord,
) -> None:
    namespace = f"{scope}-zfs-key-" + uuid4().hex[:12]
    source = RECEIVER.read_text()

    def kub(*args: str, payload: bytes | None = None, timeout: int = 30) -> None:
        with config.memory_file(kubeconfig) as fd:
            subprocess.run(
                [
                    kubectl,
                    "--kubeconfig",
                    f"/proc/self/fd/{fd}",
                    "-n",
                    namespace,
                    *args,
                ],
                pass_fds=(fd,),
                # Secret payloads go only to stdin, outside the child argv.
                input=payload,
                timeout=timeout,
                check=True,
            )

    def create(kind: str, metadata: dict[str, object], **fields: object) -> None:
        data = {"apiVersion": "v1", "kind": kind, "metadata": metadata, **fields}
        kub("create", "-f", "-", payload=json.dumps(data).encode())

    create(
        "Namespace",
        {
            "name": namespace,
            "labels": {"pod-security.kubernetes.io/enforce": "privileged"},
        },
    )
    try:
        create(
            "Pod",
            {"name": "receiver", "namespace": namespace},
            spec={
                "nodeName": f"{scope}-cp1",
                "restartPolicy": "Never",
                "activeDeadlineSeconds": 480,
                "automountServiceAccountToken": False,
                "securityContext": {
                    "runAsUser": 0,
                    "runAsGroup": 0,
                    "seccompProfile": {"type": "RuntimeDefault"},
                },
                "containers": [
                    {
                        "name": "receiver",
                        "image": image,
                        "command": [
                            "python3",
                            "-I",
                            "-B",
                            "-c",
                            "import time; time.sleep(480)",
                        ],
                        "securityContext": {
                            "allowPrivilegeEscalation": False,
                            "readOnlyRootFilesystem": True,
                            "capabilities": {"drop": ["ALL"]},
                        },
                        "volumeMounts": [
                            {"name": "key-directory", "mountPath": "/key-directory"}
                        ],
                    }
                ],
                "volumes": [
                    {
                        "name": "key-directory",
                        "hostPath": {
                            "path": f"/var/lib/{scope}-zfs/keys",
                            "type": "DirectoryOrCreate",
                        },
                    }
                ],
            },
        )
        kub(
            "wait",
            "--for=condition=Ready",
            "pod/receiver",
            "--timeout=120s",
            timeout=130,
        )
        receiver = ("receiver", "--", "python3", "-I", "-B", "-c", source)
        kub("exec", *receiver, "check", scope)
        print("Touch the YubiKey to recover the enrolled ZFS key.", flush=True)
        kub(
            "exec",
            "-i",
            *receiver,
            "install",
            scope,
            payload=key.recover(unwrap),
        )
    finally:
        kub("delete", "namespace", namespace, "--timeout=60s", timeout=70)


def main(scope: str | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    if scope is None:
        parser.add_argument("--scope", choices=zfs_key.SCOPES, required=True)
    for argument in ("talosctl", "kubectl", "unwrap"):
        parser.add_argument(f"--{argument}", type=Path, required=True)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    try:
        secrets.harden()
        scope = str(args.scope) if scope is None else scope
        key = zfs_key.key_for(scope)
        secrets.require_private_repository(root=zfs_key.ROOT, record=key.record)
        if not key.record.is_file() or key.record.is_symlink():
            raise secrets.PreflightError("Existing wrapped ZFS key is required")
        identity = zfs_key.ROOT / "secrets/wrapped" / f"{scope}-talos-bootstrap.json"
        if not identity.is_file() or identity.is_symlink():
            raise secrets.PreflightError("Existing wrapped Talos identity is required")
        talosctl = secrets.executable(args.talosctl, "talosctl")
        kubectl = secrets.executable(args.kubectl, "kubectl")
        unwrap = secrets.executable(args.unwrap, "homelab-unwrap")
        try:
            image = maintenance.python_image(zfs_key.ROOT / "clusters" / scope)
        except ValueError as exc:
            raise secrets.PreflightError(str(exc)) from exc
        node = NODE_ADDRESSES[scope]
        with credentials.ram_directory(args.ram_root):
            pass
        print(
            f"Touch the YubiKey to recover the {scope.title()} Talos identity.",
            flush=True,
        )
        with secrets.hsm_progress_terminal() as terminal:
            bundle = secrets.recover_bundle(
                unwrap,
                record=identity,
                key_id=f"homelab/v1/{scope}/talos/bootstrap/r1",
                stderr=terminal,
            )
        ca, ca_key = authority.talos_ca(bundle)
        client = credentials.issue(
            talosctl, ca, ca_key, args.ram_root, context=scope, node=node
        )
        with config.memory_file(client) as fd:
            if scope == "backup":
                backup.verify_backup_node(
                    backup.authenticated_command(talosctl, fd), fd
                )
            kubeconfig = secrets.capture_bundle(
                [
                    talosctl,
                    "kubeconfig",
                    "-",
                    "--merge=false",
                    "--talosconfig",
                    f"/proc/self/fd/{fd}",
                    "--endpoints",
                    node,
                    "--nodes",
                    node,
                ],
                timeout=30,
                pass_fds=(fd,),
            )
        deliver(scope, kubectl, kubeconfig, unwrap, image, key)
    except secrets.PreflightError as exc:
        print(f"ZFS key delivery preflight failed: {exc}", file=sys.stderr)
        return 1
    except (
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
    ):
        print(
            "ZFS key delivery failed or was interrupted. Check the last stage and temporary namespace.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
