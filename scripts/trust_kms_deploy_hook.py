#!/usr/bin/python3 -IB
"""Certbot deploy hook. Hand off only a validated public chain inside the job."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import trust_kms_acme_certbot as acme  # noqa: E402
from trust_kms_acme_state import WORKSPACE  # noqa: E402


def deploy(workspace: Path) -> None:
    lineage = workspace / "config/live" / acme.HOSTNAME
    if (
        os.environ["RENEWED_LINEAGE"] != str(lineage)
        or os.environ["RENEWED_DOMAINS"] != acme.HOSTNAME
    ):
        raise ValueError()
    acme.inspect_certificate(workspace)
    chain = (lineage / "fullchain.pem").read_bytes()
    if (
        chain
        != (lineage / "cert.pem").read_bytes() + (lineage / "chain.pem").read_bytes()
    ):
        raise ValueError()
    acme.check_successor((workspace / "previous.pem").read_bytes(), chain)
    acme.verify_chain(chain)
    with (workspace / "deployed.pem").open("xb") as candidate:
        candidate.write(chain)


if __name__ == "__main__":
    try:
        deploy(WORKSPACE)
    except Exception:
        sys.exit("Rejected Trust KMS deploy hook result.")
