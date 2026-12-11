"""Shared clients and Kubernetes response helpers for Trust smoke checks."""

import json
import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from typing import cast

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import trust_tofu as tofu  # noqa: E402

CLUSTER_NODE = "trust-cp1"
TIMEOUT = 8


def mapping(value: object) -> dict[str, object]:
    return cast(dict[str, object], value) if isinstance(value, dict) else {}


def objects(value: object) -> list[dict[str, object]]:
    return (
        [mapping(item) for item in cast(list[object], value)]
        if isinstance(value, list)
        else []
    )


def condition(resource: dict[str, object], name: str) -> bool:
    return any(
        item.get("type") == name and item.get("status") == "True"
        for item in objects(mapping(resource.get("status")).get("conditions"))
    )


class TrustSession:
    def __init__(self) -> None:
        self.talos_fd: int | None = None
        self.kube_fd: int | None = None
        self.cache_fd: int | None = None

    def connect(self, stack: ExitStack, ram_root: Path) -> None:
        tofu.recovery.secrets.harden()
        self.talos_fd = stack.enter_context(
            tofu.recovery.config.memory_file(tofu.get_talos_client(ram_root))
        )
        _, self.cache_fd = stack.enter_context(
            tofu.recovery.credentials.ram_directory(ram_root)
        )
        self.kube_fd = stack.enter_context(
            tofu.recovery.config.memory_file(
                tofu.kubeconfig_from_talos_client(self.talos_fd)
            )
        )

    def read(self, tool: str, fds: tuple[int, ...], *args: str) -> bytes:
        try:
            return tofu.recovery.secrets.capture_bundle(
                [str(tofu.SCOPE / "bin" / tool), *args],
                timeout=TIMEOUT + 2,
                pass_fds=fds,
            )
        except (OSError, RuntimeError, ValueError):
            raise AssertionError(f"{tool} query failed or timed out") from None

    def talos(self, *args: str) -> bytes:
        if self.talos_fd is None:
            raise AssertionError("Trust Talos client unavailable")
        return self.read(
            "talosctl",
            (self.talos_fd,),
            "--talosconfig",
            f"/proc/self/fd/{self.talos_fd}",
            "--endpoints",
            tofu.NODE,
            "--nodes",
            tofu.NODE,
            *args,
        )

    def kubectl(self, *args: str) -> bytes:
        if self.kube_fd is None or self.cache_fd is None:
            raise AssertionError("Trust Kubernetes client unavailable")
        return self.read(
            "kubectl",
            (self.kube_fd, self.cache_fd),
            "--kubeconfig",
            f"/proc/self/fd/{self.kube_fd}",
            "--cache-dir",
            f"/proc/self/fd/{self.cache_fd}",
            f"--request-timeout={TIMEOUT}s",
            *args,
        )

    def get(self, *args: str) -> dict[str, object]:
        return mapping(json.loads(self.kubectl("get", *args, "-o", "json")))


class TrustCase(unittest.TestCase):
    def __init__(self, method: str, session: TrustSession) -> None:
        super().__init__(method)
        self.session = session
        self.detail = ""
