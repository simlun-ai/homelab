"""Generate and wrap a registered cluster's first Talos bootstrap identity."""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cluster_clients
from homelab.talos import bootstrap


def enroll(cluster: str) -> None:
    profile = cluster_clients.profile_for(cluster)
    scope = cluster_clients.CLUSTERS / cluster
    bootstrap.require_private_repository(
        root=cluster_clients.ROOT, record=profile.record
    )
    if os.path.lexists(profile.record):
        raise bootstrap.PreflightError(
            f"{cluster.title()} bootstrap record already exists"
        )

    talosctl = bootstrap.executable(scope / "bin/talosctl", "talosctl")
    wrap = bootstrap.executable(
        Path(sys.executable).with_name("homelab-wrap"), "homelab-wrap"
    )
    bundle = bootstrap.generate_secrets(
        talosctl, bootstrap.cluster_version("talos", scope)
    )
    print(
        f"Touch the YubiKey when prompted to enroll the {cluster.title()} identity.",
        file=sys.stderr,
        flush=True,
    )
    with bootstrap.hsm_progress_terminal() as terminal:
        bootstrap.wrap_bundle(
            bundle, wrap, record=profile.record, key_id=profile.key_id, stderr=terminal
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", required=True, choices=cluster_clients.PROFILES)
    args = parser.parse_args()
    try:
        bootstrap.harden()
        enroll(args.scope)
    except bootstrap.PreflightError as exc:
        print(f"Talos bootstrap preflight failed: {exc}", file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt):
        # Child errors may include secret material.
        print(
            f"{args.scope.title()} Talos identity enrollment failed. "
            "Check the private checkout, tools, YubiKey and touch.",
            file=sys.stderr,
        )
        return 1
    print(f"Verified encrypted {args.scope.title()} bootstrap record created.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
