"""Install or rehearse Backup's retained ZFS LocalPV storage."""

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup_talos_install as backup  # noqa: E402
from homelab import helm  # noqa: E402
from homelab.talos import authority, bootstrap, config, credentials, maintenance  # noqa: E402

SCOPE = backup.SCOPE
PIN = backup.ROOT / "clusters/trust/tofu/zfs-localpv.json"
VALUES = SCOPE / "helm/values/infrastructure/zfs-localpv.yaml"
MANIFEST = SCOPE / "manifests/zfs-localpv.yaml"
NODE = "backup-cp1"
NAMESPACE = "openebs-zfs"
CLASS = "backup-zfs-retain"
DRIVER = "zfs.csi.openebs.io"
POOL = "backup-data"
CLAIMS = ("meta", "data")
DATASET_PROPERTIES = {
    "encryption": "aes-256-gcm",
    "encryptionroot": POOL,
    "keystatus": "available",
    "compression": "lz4",
}


@dataclass(frozen=True)
class Kubectl:
    executable: str
    fd: int

    @property
    def kubeconfig(self) -> str:
        return f"/proc/self/fd/{self.fd}"

    def run(
        self,
        *args: str,
        data: bytes | None = None,
        capture: bool = False,
        timeout: int = 45,
    ) -> bytes:
        result = subprocess.run(
            [self.executable, "--kubeconfig", self.kubeconfig, *args],
            input=data,
            stdout=subprocess.PIPE if capture else None,
            pass_fds=(self.fd,),
            check=True,
            timeout=timeout,
        )
        return result.stdout or b""

    def get(self, *args: str) -> object:
        return json.loads(self.run("get", *args, "-o", "json", capture=True))

    def create(self, **resource: object) -> None:
        self.run("create", "-f", "-", data=json.dumps(resource).encode())


def check_driver(kube: Kubectl) -> None:
    storage = kube.get("storageclass", CLASS)
    expected: dict[str, object] = {
        "provisioner": DRIVER,
        "reclaimPolicy": "Retain",
        "volumeBindingMode": "WaitForFirstConsumer",
        "parameters": {"fstype": "zfs", "poolname": POOL, "compression": "lz4"},
    }
    for field, value in expected.items():
        if authority.field(storage, field) != value:
            raise ValueError(f"{CLASS} has unexpected {field}")
    node = kube.get("csinode", NODE)
    drivers = authority.field(authority.field(node, "spec"), "drivers")
    if not isinstance(drivers, list) or not any(
        authority.field(driver, "name") == DRIVER
        for driver in cast(list[object], drivers)
    ):
        raise ValueError(f"{DRIVER} is not registered on {NODE}")
    for kind, field in (
        ("daemonset/zfs-localpv-node", "numberReady"),
        ("deployment/zfs-localpv-controller", "availableReplicas"),
    ):
        workload = kube.get("-n", NAMESPACE, kind)
        if authority.field(authority.field(workload, "status"), field) != 1:
            raise ValueError(f"{kind} must have one ready instance")


def install(kube: Kubectl, helm_cli: str, ram_root: Path) -> None:
    pin: object = json.loads(PIN.read_text())
    release = authority.field(pin, "version")
    repository = authority.field(pin, "repository")
    checksum = authority.field(pin, "sha256")
    if (
        not isinstance(release, str)
        or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", release)
        or not isinstance(repository, str)
        or not isinstance(checksum, str)
    ):
        raise ValueError("Invalid shared OpenEBS chart pin")
    name = f"zfs-localpv-{release}.tgz"
    print(f"Fetching checksum-pinned {name}.", flush=True)
    archive = helm.download_chart(f"{repository}/{name}", checksum)
    with credentials.ram_directory(ram_root) as (anchored, _):
        chart = Path(os.readlink(anchored)) / name
        chart.write_bytes(archive)
        kube.run("apply", "--server-side", "-f", str(MANIFEST))
        subprocess.run(
            [
                helm_cli,
                "upgrade",
                "--install",
                "zfs-localpv",
                str(chart),
                "--namespace",
                NAMESPACE,
                "--kubeconfig",
                kube.kubeconfig,
                "--values",
                str(VALUES),
                "--wait=watcher",
                "--rollback-on-failure",
                "--timeout",
                "5m",
            ],
            pass_fds=(kube.fd,),
            check=True,
            timeout=630,
        )
    check_driver(kube)
    print(f"PASS: {DRIVER} is ready on {NODE} with {CLASS}.")


def create_claim(kube: Kubectl, namespace: str, name: str) -> None:
    kube.create(
        apiVersion="v1",
        kind="PersistentVolumeClaim",
        metadata={"name": name, "namespace": namespace},
        spec={
            "storageClassName": CLASS,
            "accessModes": ["ReadWriteOnce"],
            "resources": {"requests": {"storage": "64Mi"}},
        },
    )


def create_fixture(kube: Kubectl, namespace: str, name: str, image: str) -> None:
    kube.create(
        apiVersion="v1",
        kind="Pod",
        metadata={"name": name, "namespace": namespace},
        spec={
            "nodeSelector": {"kubernetes.io/hostname": NODE},
            "restartPolicy": "Never",
            "activeDeadlineSeconds": 600,
            "automountServiceAccountToken": False,
            "securityContext": {
                "runAsUser": 1000,
                "runAsGroup": 1000,
                "runAsNonRoot": True,
                "fsGroup": 1000,
                "fsGroupChangePolicy": "OnRootMismatch",
                "seccompProfile": {"type": "RuntimeDefault"},
            },
            "containers": [
                {
                    "name": "fixture",
                    "image": image,
                    "command": [
                        "python3",
                        "-I",
                        "-B",
                        "-c",
                        "import time; time.sleep(600)",
                    ],
                    "securityContext": {
                        "allowPrivilegeEscalation": False,
                        "readOnlyRootFilesystem": True,
                        "capabilities": {"drop": ["ALL"]},
                    },
                    "volumeMounts": [
                        {"name": claim, "mountPath": f"/mnt/{claim}"}
                        for claim in CLAIMS
                    ],
                }
            ],
            "volumes": [
                {"name": claim, "persistentVolumeClaim": {"claimName": claim}}
                for claim in CLAIMS
            ],
        },
    )
    kube.run(
        "-n",
        namespace,
        "wait",
        "--for=condition=Ready",
        f"pod/{name}",
        "--timeout=180s",
        timeout=195,
    )


def fixture(kube: Kubectl, namespace: str, pod: str, operation: str) -> None:
    program = (
        "import sys\nfrom pathlib import Path\n"
        "mode, token, *claims = sys.argv[1:]\n"
        "for claim in claims:\n"
        "    path = Path('/mnt') / claim / 'localpv-fixture'\n"
        "    content = token + '/' + claim\n"
        "    if mode == 'write':\n"
        "        path.write_text(content)\n"
        "    elif path.read_text() != content:\n"
        "        raise SystemExit('Fixture did not survive on ' + claim)\n"
    )
    kube.run(
        "-n",
        namespace,
        "exec",
        f"pod/{pod}",
        "--",
        "python3",
        "-I",
        "-B",
        "-c",
        program,
        operation,
        namespace,
        *CLAIMS,
    )


def volume_for_claim(kube: Kubectl, namespace: str, claim: str) -> tuple[str, str]:
    response = kube.get("-n", namespace, "pvc", claim)
    uid = authority.field(authority.field(response, "metadata"), "uid")
    pv = authority.field(authority.field(response, "spec"), "volumeName")
    if (
        not isinstance(pv, str)
        or not re.fullmatch(r"pvc-[0-9a-f-]{36}", pv)
        or pv != f"pvc-{uid}"
    ):
        raise ValueError(f"Unexpected PV name for scratch claim {claim}")
    spec = authority.field(kube.get("pv", pv), "spec")
    claim_ref = authority.field(spec, "claimRef")
    csi = authority.field(spec, "csi")
    if (
        authority.field(spec, "persistentVolumeReclaimPolicy") != "Retain"
        or authority.field(claim_ref, "namespace") != namespace
        or authority.field(claim_ref, "name") != claim
        or authority.field(claim_ref, "uid") != uid
        or authority.field(csi, "driver") != DRIVER
        or authority.field(csi, "volumeHandle") != pv
    ):
        raise ValueError(f"Unexpected binding or retention policy for scratch PV {pv}")
    return pv, f"{POOL}/{pv}"


def check_datasets(kube: Kubectl, datasets: list[str]) -> None:
    output = kube.run(
        "-n",
        NAMESPACE,
        "exec",
        "daemonset/zfs-localpv-node",
        "-c",
        "openebs-zfs-plugin",
        "--",
        "chroot",
        "/host",
        "/usr/local/sbin/zfs",
        "get",
        "-H",
        "-o",
        "name,property,value",
        ",".join(DATASET_PROPERTIES),
        *datasets,
        capture=True,
    )
    properties: dict[tuple[str, str], str] = {}
    for line in output.decode().splitlines():
        dataset, name, value = line.split("\t")
        properties[dataset, name] = value
    for dataset in datasets:
        for field, value in DATASET_PROPERTIES.items():
            if properties.get((dataset, field)) != value:
                raise ValueError(f"{dataset} must report {field}={value}")


def rehearse(kube: Kubectl, image: str) -> None:
    check_driver(kube)
    namespace = "backup-localpv-test-" + uuid4().hex[:12]
    print(f"Disposable rehearsal namespace {namespace}", flush=True)
    kube.create(
        apiVersion="v1",
        kind="Namespace",
        metadata={
            "name": namespace,
            "labels": {"pod-security.kubernetes.io/enforce": "restricted"},
        },
    )
    for claim in CLAIMS:
        create_claim(kube, namespace, claim)
    create_fixture(kube, namespace, "writer", image)
    fixture(kube, namespace, "writer", "write")
    volumes = [volume_for_claim(kube, namespace, claim) for claim in CLAIMS]
    datasets = [dataset for _, dataset in volumes]
    if len(set(datasets)) != len(CLAIMS):
        raise ValueError("Expected a separate backing dataset for each scratch claim")
    check_datasets(kube, datasets)
    print(
        "PASS: both mounts are writable as UID 1000 and inherit Backup ZFS encryption.",
        flush=True,
    )
    kube.run("-n", namespace, "delete", "pod/writer", "--timeout=90s", timeout=105)
    create_fixture(kube, namespace, "reader", image)
    fixture(kube, namespace, "reader", "read")
    print("PASS: both fixtures survived pod replacement.", flush=True)
    kube.run("-n", namespace, "delete", "pod/reader", "--timeout=90s", timeout=105)
    kube.run("-n", namespace, "delete", "pvc", *CLAIMS, "--timeout=90s", timeout=105)
    for pv, _ in volumes:
        kube.run(
            "wait",
            "--for=jsonpath={.status.phase}=Released",
            f"pv/{pv}",
            "--timeout=90s",
            timeout=105,
        )
    check_datasets(kube, datasets)
    for pv, dataset in volumes:
        print(f"PASS: released scratch PV {pv} retained {dataset}.", flush=True)
    kube.run("delete", "namespace", namespace, "--timeout=90s", timeout=105)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "rehearse"))
    parser.add_argument("--unwrap", type=Path, required=True)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    try:
        bootstrap.harden()
        bootstrap.require_private_repository(root=backup.ROOT, record=backup.RECORD)
        talosctl = bootstrap.executable(SCOPE / "bin/talosctl", "talosctl")
        kubectl = bootstrap.executable(SCOPE / "bin/kubectl", "kubectl")
        unwrap = bootstrap.executable(args.unwrap, "homelab-unwrap")
        with credentials.ram_directory(args.ram_root):
            pass
        client = backup.issue_client(
            talosctl, backup.recover_identity(unwrap), args.ram_root
        )
        with config.memory_file(client) as fd:
            command = backup.authenticated_command(talosctl, fd)
            backup.verify_backup_node(command, fd)
            backup.verify_data_pool(command, fd, "status")
            kubeconfig = config.kubernetes_client(command, fd)
        with config.memory_file(kubeconfig) as fd:
            kube = Kubectl(kubectl, fd)
            if args.action == "install":
                install(
                    kube,
                    bootstrap.executable(SCOPE / "bin/helm", "helm"),
                    args.ram_root,
                )
            else:
                rehearse(kube, maintenance.python_image(SCOPE))
    except (AssertionError, ValueError, KeyError) as exc:
        print(f"Backup LocalPV {args.action} stopped. {exc}", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, subprocess.SubprocessError, KeyboardInterrupt):
        print(
            f"Backup LocalPV {args.action} stopped. Review the last command and any scratch namespace.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
