"""ACME state generation/recovery inside the coordinator's isolated tmpfs."""

import base64
import configparser
import json
import os
import resource
import shutil
import subprocess
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization

sys.path.insert(0, str(Path(__file__).resolve().parent))

import trust_kms_acme_certbot as acme  # noqa: E402
from trust_kms_acme_profile import EMAIL, TOKEN, profile  # noqa: E402
from trust_kms_acme_state import LIMIT, WORKSPACE, restore, snapshot  # noqa: E402

DEPLOY_HOOK = "/usr/local/lib/trust-kms-acme/trust_kms_deploy_hook.py"


def verify_production(
    workspace: Path, *, allow_expired: bool = False, ca_file: Path = acme.CA_FILE
) -> None:
    lineage = workspace / "config/live" / acme.HOSTNAME
    fullchain = (lineage / "fullchain.pem").read_bytes()
    if (
        fullchain
        != (lineage / "cert.pem").read_bytes() + (lineage / "chain.pem").read_bytes()
    ):
        raise ValueError("Full chain does not match the certificate and chain")
    acme.verify_chain(fullchain, allow_expired=allow_expired, ca_file=ca_file)


def restore_public_chain(workspace: Path, fullchain: bytes) -> None:
    """Replace only the active certificate files inside the disposable workspace."""
    lineage = workspace / "config/live" / acme.HOSTNAME
    certificate = acme.check_successor(
        (lineage / "fullchain.pem").read_bytes(), fullchain
    )
    leaf = certificate.public_bytes(serialization.Encoding.PEM)
    # Write through Certbot's existing live links, preserving the lineage layout.
    (lineage / "cert.pem").write_bytes(leaf)
    (lineage / "chain.pem").write_bytes(fullchain[len(leaf) :])
    (lineage / "fullchain.pem").write_bytes(fullchain)


def check_renewal_config(
    workspace: Path, environment: str, *, deployed: bool = False
) -> None:
    config = configparser.ConfigParser(interpolation=None)
    # Certbot uses ConfigObj: lineage metadata precedes [renewalparams].
    # Give those top-level keys a synthetic section for the stdlib INI parser.
    filename = workspace / "config/renewal" / f"{acme.HOSTNAME}.conf"
    config.read_string("[lineage]\n" + filename.read_text(encoding="utf-8"))
    parameters = config["renewalparams"]
    if (
        parameters["server"] != profile(environment).server
        or parameters["authenticator"] != "dns-cloudflare"
        or parameters["dns_cloudflare_credentials"] != str(workspace / "cloudflare.ini")
        or any(
            key.endswith("_hook")
            and value not in ("", "None")
            and not (deployed and key == "renew_hook" and value == DEPLOY_HOOK)
            for key, value in parameters.items()
        )
    ):
        raise ValueError("Unexpected renewal settings")


def main() -> int:
    created = False
    stage = "coordinator and RAM preflight"
    try:
        scheduled = sys.argv[1:] == ["production", "scheduled"]
        verify_only = sys.argv[1:] == ["production", "verify-only"]
        if len(sys.argv) > 2 and not (scheduled or verify_only):
            raise ValueError()
        environment_name = sys.argv[1] if len(sys.argv) >= 2 else "staging"
        profile(environment_name)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.umask(0o077)
        acme.require_coordinator_hardening()
        fd = os.open(acme.RAM_ROOT, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            acme.require_noswap_mount(fd)
        finally:
            os.close(fd)
        stage = "request validation"
        request = json.loads(sys.stdin.buffer.read(2 * LIMIT + 1))
        if scheduled and request.get("mode") != acme.renewal_mode():
            raise ValueError("Renewal policy changed during the check")
        email = request["email"]
        if not isinstance(email, str) or len(email) > 254 or not EMAIL.fullmatch(email):
            raise ValueError()
        token = base64.b64decode(request["token"], validate=True)
        if not TOKEN.fullmatch(token):
            raise ValueError()
        WORKSPACE.mkdir(mode=0o700)
        created = True
        accounts: dict[Path, bytes] = {}
        recovered = request["state"] is not None
        saved = request.get("fullchain")
        if verify_only and not recovered:
            raise ValueError("Missing state for verification")
        if scheduled and (not recovered or saved is None):
            raise ValueError("Scheduled checks require existing production state")
        if saved is not None and (not recovered or environment_name != "production"):
            raise ValueError("Unexpected public certificate")
        if recovered:
            stage = "restoring wrapped state"
            restore(
                WORKSPACE,
                base64.b64decode(request["state"], validate=True),
                environment=environment_name,
            )
            stage = "checking recovered renewal configuration"
            check_renewal_config(WORKSPACE, environment_name)
            if saved is not None:
                stage = "restoring saved production certificate"
                restore_public_chain(WORKSPACE, base64.b64decode(saved, validate=True))
            paused = environment_name == "production" and (
                acme.PRODUCTION_RENEWAL_PAUSED or verify_only
            )
            if paused:
                print(
                    "Production renewal paused for staging. Verifying the existing certificate only.",
                    file=sys.stderr,
                    flush=True,
                )
            stage = "inspecting recovered certificate and key"
            before, key = acme.inspect_certificate(
                WORKSPACE, allow_expired=environment_name == "production" and not paused
            )
            if environment_name == "production":
                stage = "verifying recovered production trust"
                verify_production(WORKSPACE, allow_expired=not paused)
            accounts = {
                p.relative_to(WORKSPACE): p.read_bytes()
                for p in (WORKSPACE / "config/accounts").rglob("private_key.json")
            }
            if len(accounts) != 1:
                raise ValueError()
            if paused:
                # The timer and workstation both reach this boundary. Do not
                # prepare DNS credentials or invoke Certbot during the hold.
                fullchain = WORKSPACE / "config/live" / acme.HOSTNAME / "fullchain.pem"
                sys.stdout.buffer.write(fullchain.read_bytes())
                sys.stdout.buffer.flush()
                return 0
        else:
            before, key = b"", b""
        stage = "preparing the RAM credentials file"
        (WORKSPACE / "cloudflare.ini").write_bytes(
            b"dns_cloudflare_api_token = " + token + b"\n"
        )
        environment = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(WORKSPACE),
            "TMPDIR": str(WORKSPACE),
        }
        for name in ("CONFIG", "CACHE", "DATA", "STATE"):
            environment[f"XDG_{name}_HOME"] = str(WORKSPACE)
        print(
            f"Checking recovered {environment_name} state for renewal."
            if recovered
            else f"Issuing fresh {environment_name} state.",
            file=sys.stderr,
            flush=True,
        )
        stage = "Certbot renewal check" if recovered else "Certbot issuance"
        command = acme.certbot_command(
            WORKSPACE, email, renew=recovered, environment=environment_name
        )
        if scheduled and saved is not None:
            (WORKSPACE / "previous.pem").write_bytes(
                base64.b64decode(saved, validate=True)
            )
            command.extend(["--deploy-hook", DEPLOY_HOOK])
        subprocess.run(
            command,
            cwd=WORKSPACE,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=acme.CERTBOT_TIMEOUT,
        )
        stage = "inspecting issued certificate and key"
        print(
            "Inspecting the resulting certificate and key.", file=sys.stderr, flush=True
        )
        after, new_key = acme.inspect_certificate(WORKSPACE)
        stage = "checking issued renewal configuration"
        print(
            "Checking the resulting Certbot renewal configuration.",
            file=sys.stderr,
            flush=True,
        )
        check_renewal_config(WORKSPACE, environment_name, deployed=scheduled)
        if environment_name == "production":
            stage = "verifying issued production trust"
            print(
                "Verifying the resulting production certificate chain.",
                file=sys.stderr,
                flush=True,
            )
            verify_production(WORKSPACE)
            print(
                "PASS: production certificate name, key, validity and system-trusted chain verified.",
                file=sys.stderr,
                flush=True,
            )
        stage = "checking account and TLS key continuity"
        after_accounts = {
            p.relative_to(WORKSPACE): p.read_bytes()
            for p in (WORKSPACE / "config/accounts").rglob("private_key.json")
        }
        if recovered and (
            (environment_name == "staging" and before == after)
            or key != new_key
            or after_accounts != accounts
        ):
            raise ValueError()
        if recovered and environment_name == "production":
            print(
                "PASS: reused existing production certificate; renewal was not due."
                if before == after
                else "PASS: renewed production certificate with the existing account and TLS key.",
                file=sys.stderr,
                flush=True,
            )
        stage = "serializing verified state"
        if recovered and environment_name == "production":
            # Never return a new secret snapshot for a same-key production renewal.
            fullchain = WORKSPACE / "config/live" / acme.HOSTNAME / "fullchain.pem"
            chain = fullchain.read_bytes()
            if scheduled:
                # A nonzero deploy hook exit alone need not fail certbot renew.
                # Require the hook's exact output for every changed chain.
                stage = "checking deploy hook result"
                previous = (WORKSPACE / "previous.pem").read_bytes()
                candidate = WORKSPACE / "deployed.pem"
                if chain != previous or candidate.exists():
                    if candidate.read_bytes() != chain:
                        raise ValueError()
            sys.stdout.buffer.write(chain)
        else:
            sys.stdout.buffer.write(snapshot(WORKSPACE, environment=environment_name))
        sys.stdout.buffer.flush()
    except acme.AcmeError as exc:
        print(f"ACME state operation failed during {stage}: {exc}", file=sys.stderr)
        return 1
    except subprocess.TimeoutExpired as exc:
        print(
            f"ACME state operation timed out during {stage} after {exc.timeout} seconds.",
            file=sys.stderr,
        )
        return 1
    except subprocess.CalledProcessError as exc:
        print(
            f"ACME state operation failed during {stage} with exit status {exc.returncode}.",
            file=sys.stderr,
        )
        return 1
    except Exception:
        print(
            f"ACME state operation failed during {stage}; private details suppressed.",
            file=sys.stderr,
        )
        return 1
    finally:
        # The transient service's private mount is destroyed even on termination.
        if created:
            shutil.rmtree(WORKSPACE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
