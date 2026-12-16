"""Share one Talos client and one fresh Kubernetes client per Backup smoke run."""

from contextlib import ExitStack
from dataclasses import dataclass
from functools import cached_property

from upgrade import Talos

import cluster_clients
from homelab.talos import bootstrap, config


@dataclass(frozen=True)
class BackupSession(Talos):
    stack: ExitStack

    @cached_property
    def kube_fd(self) -> int:
        # Keep the expiry check independent of the interactive session's age.
        fresh = cluster_clients.kubeconfig_from_talos_client("backup", self.fd)
        return self.stack.enter_context(config.memory_file(fresh))

    def read(self, *args: str, timeout: float = 10) -> bytes:
        try:
            return bootstrap.capture_bundle(
                [*self.command, *args], timeout=timeout, pass_fds=(self.fd,)
            )
        except (OSError, RuntimeError, ValueError):
            raise AssertionError("Backup Talos query failed or timed out") from None
