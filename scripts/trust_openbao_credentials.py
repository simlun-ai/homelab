"""Stream a Trust OpenBao UI token or Zot publisher password to a pipe."""

import argparse
import subprocess
import sys
from collections.abc import Sequence
from http.client import HTTPException
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trust_openbao
from homelab import openbao, openbao_inventory
from homelab.secret_inventory import Generate, load_inventory

# OpenBao declaration: secrets/openbao/workload-kv/trust/zot/publisher-password.yaml
ZOT_PASSWORD = "trust/zot/publisher-password"


def zot_password() -> str:
    entry = load_inventory().openbao.get(f"workload-kv/{ZOT_PASSWORD}")
    if entry is None or not isinstance(entry.provision, Generate):
        raise ValueError("Expected a generated Zot publisher password")
    token = trust_openbao.operator_token("trust-zot-publisher")
    return openbao_inventory.password(
        openbao.Client(token), ZOT_PASSWORD, entry.provision
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("zot-publisher", "ui-token"))
    args = parser.parse_args(argv)
    try:
        trust_openbao.secrets.harden()
        try:
            trust_openbao.secrets.require_pipe()
        except ValueError:
            print("Pipe the credential directly to its consumer.", file=sys.stderr)
            return 1
        if args.action == "ui-token":
            credential = trust_openbao.operator_token(
                "root",
                type="service",
                ttl="1h",
                explicit_max_ttl="1h",
                renewable=False,
            )
        else:
            credential = zot_password()
        print(credential, flush=True)
        return 0
    except openbao.APIError as error:
        print(str(error), file=sys.stderr)
    except trust_openbao.secrets.PreflightError as error:
        print(f"OpenBao preflight failed. {error}", file=sys.stderr)
    except (
        OSError,
        HTTPException,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
    ):
        print(
            "OpenBao credential recovery stopped. Check setup and the runbook.",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
