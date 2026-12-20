"""Check or seed the declared OpenBao inventory with a scoped operator token."""

import argparse
import subprocess
import sys
from collections import Counter
from collections.abc import Sequence
from http.client import HTTPException
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trust_openbao
from homelab import openbao, openbao_inventory
from homelab.secret_inventory import (
    Certificate,
    Declaration,
    Derive,
    Inventory,
    Transit,
    load_inventory,
)


def guidance(entry: Declaration, status: str, states: dict[str, str]) -> str:
    if status not in ("missing", "recover"):
        return ""
    spec = entry.provision
    if isinstance(spec, Transit):
        return "Investigate the Transit key and restore required versions before use"
    if isinstance(spec, Certificate):
        return "Check certificate issuance and publication on Trust"
    if status == "recover":
        return "Investigate history and recover the original entry before seeding"
    if isinstance(spec, Derive):
        source = f"workload-kv/{spec.source}"
        if states[source] != "present":
            return f"Resolve {source} first"
        return "Review first creation from the existing password"
    return "Confirm first creation before seeding"


def run(client: openbao.Client, inventory: Inventory, *, seed: bool) -> int:
    entries = inventory.openbao
    states: dict[str, str] = {}
    counts: Counter[str] = Counter()
    # Keep dependencies in order and show externally managed entries last.
    paths = sorted(
        entries,
        key=lambda path: isinstance(entries[path].provision, (Certificate, Transit)),
    )
    path = "inventory"
    try:
        # Inspect the entire eligible set before generating or writing anything.
        for path in paths:
            spec = entries[path].provision
            key = path.partition("/")[2]
            if seed and isinstance(spec, (Certificate, Transit)):
                states[path] = "external"
            elif isinstance(spec, Transit):
                states[path] = openbao_inventory.transit_state(client, key, spec)
            else:
                states[path] = openbao_inventory.state(client, key)

        # A surviving verifier is evidence of a lost password, even after
        # complete removal of the source's KV metadata.
        for path, entry in entries.items():
            spec = entry.provision
            if isinstance(spec, Derive) and states[path] != "missing":
                source = f"workload-kv/{spec.source}"
                if states[source] == "missing":
                    states[source] = "recover"

        blocked = "recover" in states.values()
        for path in paths:
            entry = entries[path]
            status = states[path]
            if seed and not blocked and status == "missing":
                status = openbao_inventory.create(
                    client,
                    path.partition("/")[2],
                    openbao_inventory.candidate(client, entry, inventory),
                )
            if seed and status == "present":
                status = "unchanged"
            counts[status] += 1
            hint = guidance(entry, status, states)
            print(
                f"{status.upper():<9}  {path}" + (f"  {hint}" if hint else ""),
                flush=True,
            )
    except (
        OSError,
        HTTPException,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
    ) as error:
        code = f" (HTTP {error.status})" if isinstance(error, openbao.APIError) else ""
        print(
            f"ERROR      {path}{code}  Verify the entry and its permissions. "
            "Run make -C secrets check before retrying.",
            file=sys.stderr,
        )
        return 1
    if seed:
        if blocked:
            print(
                "No entries written. Resolve recovery items before seeding.",
                file=sys.stderr,
            )
            return 1
        print(
            f"\n{counts['created']} created, {counts['unchanged']} unchanged, "
            f"{counts['external']} externally managed"
        )
    return int(bool(counts["missing"] or counts["recover"]))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "seed"))
    action = parser.parse_args(argv).action
    try:
        inventory = load_inventory()
    except (ValueError, OSError):
        print(
            "Invalid public inventory. Run make -C secrets validate.", file=sys.stderr
        )
        return 1
    try:
        trust_openbao.secrets.harden()
        token = trust_openbao.operator_token(f"trust-workload-{action}")
        return run(openbao.Client(token), inventory, seed=action == "seed")
    except trust_openbao.secrets.PreflightError as error:
        print(f"OpenBao preflight failed. {error}", file=sys.stderr)
    except (
        OSError,
        HTTPException,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
    ):
        print(
            "OpenBao authorization failed. Check Trust, the wrapped credential and the YubiKey.",
            file=sys.stderr,
        )
    except KeyboardInterrupt:
        print(
            "Interrupted. Run make -C secrets check before retrying.", file=sys.stderr
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
