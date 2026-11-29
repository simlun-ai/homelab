"""Issue Trust Talos client credentials through the native signer."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trust_talos_config as config
from homelab.talos import credentials as common_credentials
from homelab.talos.credentials import (
    interrupted as interrupted,
)
from homelab.talos.credentials import (
    ram_directory as ram_directory,
)
from homelab.talos.credentials import (
    require_tmpfs as require_tmpfs,
)


def issue(
    talosctl: str,
    ca_crt: bytes,
    ca_key: bytes,
    root: Path,
    *,
    context: str = config.CLUSTER,
    node: str | None = None,
) -> bytes:
    return common_credentials.issue(
        talosctl, ca_crt, ca_key, root, context=context, node=node
    )
