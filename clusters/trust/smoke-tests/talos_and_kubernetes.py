"""Check encrypted boot volumes, the OS mirror, and Kubernetes readiness."""

import re

import yaml
from smoke_support import CLUSTER_NODE, TrustCase, condition, mapping

from homelab.talos import credentials


class TalosAndKubernetes(TrustCase):
    def test_kubernetes_admin_certificate_expires_in_eight_hours(self) -> None:
        if self.session.kube_fd is None:
            self.fail("Trust Kubernetes client unavailable")
        credentials.check_admin_kubeconfig_expiry(self.session.kube_fd)

    def encrypted_volume_ready(self, name: str) -> None:
        volume = mapping(
            yaml.safe_load(
                self.session.talos("get", "volumestatus", name, "-o", "yaml")
            )
        )
        spec = mapping(volume.get("spec"))
        self.assertTrue(
            spec.get("phase") == "ready" and spec.get("encryptionProvider") == "luks2",
            f"{name} must be ready with LUKS2",
        )

    def test_state_volume_ready_with_luks2(self) -> None:
        self.encrypted_volume_ready("STATE")

    def test_ephemeral_volume_ready_with_luks2(self) -> None:
        self.encrypted_volume_ready("EPHEMERAL")

    def test_os_raid1_has_two_healthy_members(self) -> None:
        mdstat = self.session.talos("read", "/proc/mdstat").decode()
        self.assertTrue(
            re.search(r"(?m)^[^\n]*active raid1[^\n]*\n[^\n]*\[2/2\]\s+\[UU\]", mdstat)
            and not re.search(r"(?m)\b(?:recovery|resync|reshape)\s*=", mdstat),
            "Expected a healthy two-member RAID1 array",
        )

    def test_kubernetes_api_ready(self) -> None:
        self.assertTrue(
            self.session.kubectl("get", "--raw=/readyz").strip() == b"ok",
            "Expected /readyz to return ok",
        )

    def test_trust_node_ready(self) -> None:
        node = self.session.get("node", CLUSTER_NODE)
        self.assertTrue(condition(node, "Ready"), f"{CLUSTER_NODE} is not Ready")
