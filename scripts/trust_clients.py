"""Recover the Trust cert-manager DNS token independently of cluster credentials."""

import re
import sys
from pathlib import Path

import trust_talos_secrets as secrets

ROOT = secrets.ROOT
SCOPE = ROOT / "clusters/trust"
CLOUDFLARE_RECORD = ROOT / "secrets/wrapped/trust-cert-manager-cloudflare.json"
CLOUDFLARE_KEY_ID = "homelab/v1/trust/cert-manager/dns-api/cloudflare/r1"


def recover_cloudflare_token() -> str:
    unwrap = secrets.executable(
        Path(sys.executable).with_name("homelab-unwrap"), "homelab-unwrap"
    )
    print("Touch the YubiKey to recover the Trust cert-manager DNS token.", flush=True)
    with secrets.hsm_progress_terminal() as terminal:
        token = secrets.recover_bundle(
            unwrap, record=CLOUDFLARE_RECORD, key_id=CLOUDFLARE_KEY_ID, stderr=terminal
        )
    if not re.fullmatch(rb"[!-~]{1,512}", token):
        raise secrets.PreflightError(
            "The wrapped cert-manager record must contain only the Cloudflare token"
        )
    return token.decode("ascii")
