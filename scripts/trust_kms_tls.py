"""Report public daemon status. Only the renewal helper activates TLS."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from homelab.trust_kms import tls  # noqa: E402


def main() -> int:
    try:
        tls.harden_process()
        tls.require_memory_policy()
        if sys.argv[1:] != ["status"]:
            raise ValueError()
        status = tls.local("status")
        if status.get("error") is not None:
            raise ValueError()
        # Only daemon-owned public fields may reach the terminal or SSH stdout.
        fields = (
            "protocol",
            "instance",
            "kms_state",
            "tls_state",
            "endpoint",
            "fingerprint",
            "cert_not_after",
        )
        result = {field: status[field] for field in fields}
        result["reload_supported"] = status.get("reload_supported") is True
        print(json.dumps(result))
    except Exception:
        print(
            "TLS status unavailable. Check the listener service.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
