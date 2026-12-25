"""Rehearse production recovery with disposable keys and a local test CA."""

import base64
import fcntl
import io
import json
import os
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock, patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

import trust_kms_acme_certbot as acme
import trust_kms_acme_profile as profiles
import trust_kms_acme_record as records
import trust_kms_acme_state as state
import trust_kms_acme_state_operator as operator
import trust_kms_acme_state_remote as remote
import trust_kms_deploy_hook as hook
import trust_kms_renewal as renewal

PEM = serialization.Encoding.PEM
PRODUCTION = profiles.profile("production")


class PublicChainTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = self.root / "store"
        self.store.mkdir()
        self.workspace = self.root / "session"
        self.enterContext(patch.object(renewal, "ROOT", self.root))
        self.now = datetime.now(UTC)
        self.ca_key = ec.generate_private_key(ec.SECP256R1())
        self.key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Disposable CA")])
        self.ca = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(self.ca_key.public_key())
            .serial_number(1)
            .not_valid_before(self.now - timedelta(days=100))
            .not_valid_after(self.now + timedelta(days=100))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .sign(self.ca_key, hashes.SHA256())
        )
        self.ca_file = self.root / "public-ca.pem"
        self.ca_file.write_bytes(self.ca.public_bytes(PEM))
        self.old = self.issue(-60, -1)
        self.new = self.issue(-1, 60)
        self.record = self.store / PRODUCTION.filename
        self.wrapped = json.dumps(
            {
                "format": "homelab-wrap-v1",
                "key_id": PRODUCTION.key_id,
                "root_key": "golden-1",
                "revision": 1,
                "salt": base64.b64encode(b"s" * 32).decode(),
                "nonce": base64.b64encode(b"n" * 12).decode(),
                "ciphertext": base64.b64encode(b"public-test-data" * 2).decode(),
            }
        ).encode()
        self.record.write_bytes(self.wrapped)
        self.saved = records.chain_path(self.record, self.wrapped)
        self.enterContext(
            patch.object(
                profiles.Profile,
                "directory",
                new_callable=PropertyMock,
                return_value=self.store,
            )
        )
        self.enterContext(
            patch.object(
                acme,
                "verify_chain",
                side_effect=partial(acme.verify_chain, ca_file=self.ca_file),
            )
        )
        self.enterContext(
            patch.object(
                remote,
                "verify_production",
                side_effect=partial(remote.verify_production, ca_file=self.ca_file),
            )
        )

    def issue(self, start: int, end: int, *, other_key: bool = False) -> bytes:
        key = ec.generate_private_key(ec.SECP256R1()) if other_key else self.key
        cert = (
            x509.CertificateBuilder()
            .subject_name(
                x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, acme.HOSTNAME)])
            )
            .issuer_name(self.ca.subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(self.now + timedelta(days=start))
            .not_valid_after(self.now + timedelta(days=end))
            .add_extension(
                x509.SubjectAlternativeName([x509.DNSName(acme.HOSTNAME)]),
                critical=False,
            )
            .sign(self.ca_key, hashes.SHA256())
        )
        return cert.public_bytes(PEM) + self.ca.public_bytes(PEM)

    def access(self, action: str, request: bytes = b"") -> bytes:
        with patch.object(
            records.os, "fstat", return_value=SimpleNamespace(st_uid=0, st_mode=0o40700)
        ):
            return records.access(action, request, environment="production")

    def snapshot(self, certificate: bytes | None = None) -> bytes:
        chain = self.old if certificate is None else certificate
        source = self.root / "source"
        config = source / "config"
        account = config / "accounts/example"
        account.mkdir(parents=True)
        (account / "private_key.json").write_bytes(b"disposable-account")
        (config / "renewal").mkdir()
        (config / "renewal" / f"{acme.HOSTNAME}.conf").write_text(
            f"[renewalparams]\nserver = {PRODUCTION.server}\nauthenticator = dns-cloudflare\n"
            f"dns_cloudflare_credentials = {self.workspace / 'cloudflare.ini'}\n"
        )
        live = config / "live" / acme.HOSTNAME
        archive = config / "archive" / acme.HOSTNAME
        live.mkdir(parents=True)
        archive.mkdir(parents=True)
        for name, data in {
            "privkey": self.key.private_bytes(
                PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            ),
            "cert": acme.public_leaf(chain).public_bytes(PEM),
            "chain": self.ca.public_bytes(PEM),
            "fullchain": chain,
        }.items():
            (archive / f"{name}1.pem").write_bytes(data)
            (live / f"{name}.pem").symlink_to(
                f"../../archive/{acme.HOSTNAME}/{name}1.pem"
            )
        return state.snapshot(source, environment="production")

    def test_due_renewal_and_restart_reuse_original_wrapped_identity(self) -> None:
        seed = self.snapshot()
        seen: list[bytes] = []
        activated: list[bytes] = []
        armed: list[bytes] = []

        def certbot(command: list[str], **kwargs: object) -> None:
            self.assertEqual(command[0], "/usr/bin/certbot")
            self.assertIn("renew", command)
            self.assertIn("--reuse-key", command)
            self.assertNotIn("--force-renewal", command)
            live = self.workspace / "config/live" / acme.HOSTNAME
            self.assertTrue((live / "cert.pem").is_symlink())
            seen.append((live / "fullchain.pem").read_bytes())
            if seen[-1] == self.old:
                (live / "cert.pem").write_bytes(
                    acme.public_leaf(self.new).public_bytes(PEM)
                )
                (live / "fullchain.pem").write_bytes(self.new)

        def exchange(
            command: list[str], request: bytes, *, limit: int = state.LIMIT
        ) -> bytes:
            if command[0].endswith("-record"):
                return self.access(command[1], request)
            if command[0].endswith("-renew"):
                if command[1] == "status":
                    return json.dumps(
                        {
                            "mounted": False,
                            "generation": "before-stop",
                            "timer": "inactive",
                            "production_renewal_paused": acme.PRODUCTION_RENEWAL_PAUSED,
                        }
                    ).encode()
                self.assertEqual(command[1], "authorize")
                self.assertEqual(len(activated), len(armed))
                self.assertEqual(
                    renewal.inputs(request),
                    {
                        "instance": "test",
                        "generation": "before-stop",
                        "record": records.digest(self.wrapped),
                        "email": "test@example.org",
                        "token": base64.b64encode(b"public-dummy-token").decode(),
                        "state": base64.b64encode(seed).decode(),
                    },
                )
                armed.append(request)
                with patch.object(renewal, "listener", side_effect=listener):
                    renewal.activate(renewal.inputs(request), self.saved.read_bytes())
                return b"ok\n"
            if command[0].endswith("-tls"):
                self.assertEqual(command[1], "status")
                return b'{"instance":"test","tls_state":"disabled","kms_state":"locked","reload_supported":true}'
            expected = ["/usr/local/sbin/trust-kms-acme-state", "production"]
            if acme.PRODUCTION_RENEWAL_PAUSED:
                expected.append("verify-only")
            self.assertEqual(command, expected)
            output = io.BytesIO()
            with (
                patch.object(remote.sys, "argv", command),
                patch.object(remote.sys, "stdin", Mock(buffer=io.BytesIO(request))),
                patch.object(remote.sys, "stdout", Mock(buffer=output)),
                patch.object(remote, "WORKSPACE", self.workspace),
                patch.object(acme, "RAM_ROOT", self.root),
                patch.object(acme, "require_coordinator_hardening"),
                patch.object(acme, "require_noswap_mount"),
                patch.object(remote.resource, "setrlimit"),
                patch.object(remote.os, "umask"),
                patch.object(
                    remote,
                    "subprocess",
                    Mock(
                        wraps=subprocess,
                        run=certbot,
                        TimeoutExpired=subprocess.TimeoutExpired,
                        CalledProcessError=subprocess.CalledProcessError,
                    ),
                ),
            ):
                self.assertEqual(remote.main(), 0)
            self.assertFalse(self.workspace.exists())
            self.assertEqual(output.getvalue(), self.new)
            return output.getvalue()

        def listener(action: str, **fields: str) -> dict[str, str]:
            if action == "status":
                return {
                    "instance": "test",
                    "tls_state": "disabled",
                    "kms_state": "locked",
                }
            self.assertEqual(action, "authorize-tls")
            self.assertEqual(fields["expected_instance"], "test")
            activated.append(base64.b64decode(fields["certificate"]))
            self.assertEqual(
                base64.b64decode(fields["private_key"]), operator.identity(seed)[0]
            )
            return {
                "instance": "test",
                "tls_state": "active",
                "kms_state": "locked",
                "fingerprint": renewal.fingerprint(acme.public_leaf(self.new)),
            }

        with (
            patch.object(operator, "require_store", return_value=self.root),
            patch.object(operator, "exchange", side_effect=exchange),
            patch.object(operator, "crypt", return_value=seed) as crypt,
            patch.object(
                operator.secrets, "recover_bundle", return_value=b"public-dummy-token"
            ),
            patch("builtins.print"),
        ):
            for paused in (False, False, True):
                with patch.object(acme, "PRODUCTION_RENEWAL_PAUSED", paused):
                    operator.operate(
                        "recover",
                        "test@example.org",
                        "/wrap",
                        "/unwrap",
                        environment="production",
                        authorize_tls=True,
                    )
                crypt.assert_called_once_with(
                    "/unwrap", self.wrapped, wrap=False, environment="production"
                )
                crypt.reset_mock()
                self.assertEqual(self.record.read_bytes(), self.wrapped)
                self.assertEqual(self.saved.read_bytes(), self.new)
                self.assertFalse((self.store / "archive").exists())
        self.assertEqual(seen, [self.old, self.new])
        self.assertEqual(activated, [self.new] * 3)
        self.assertEqual(len(armed), 3)
        leaf = acme.public_leaf(self.new)
        self.assertEqual(
            json.loads(self.access("status")),
            {
                "saved_fingerprint": leaf.fingerprint(hashes.SHA256()).hex(),
                "saved_cert_not_before": leaf.not_valid_before_utc.isoformat(),
                "saved_cert_not_after": leaf.not_valid_after_utc.isoformat(),
            },
        )

    def request(self, chain: bytes, previous: bytes | None) -> bytes:
        return json.dumps(
            {
                "expected": records.digest(self.wrapped),
                "expected_chain": records.digest(previous),
                "fullchain": base64.b64encode(chain).decode(),
            }
        ).encode()

    def test_validation_and_compare_and_replace_before_writing(self) -> None:
        self.assertIsNone(json.loads(self.access("status"))["saved_fingerprint"])
        first = self.request(self.new, None)
        self.access("save-chain", first)
        with self.assertRaises(ValueError):
            self.access("save-chain", first)
        with self.assertRaises(ValueError):
            records.access("save-chain", first, environment="staging")
        for bad in (
            b"",
            self.new + b"unexpected",
            self.new + b"-----BEGIN PRIVATE KEY-----\n",
            self.new + self.issue(-1, 60),
            self.old,
            self.issue(-2, 50),
            self.issue(0, 50),
            self.issue(1, 60),
            self.issue(-1, 60, other_key=True),
            b"X" * (acme.CHAIN_LIMIT + 1),
        ):
            with self.assertRaises(ValueError):
                self.access("save-chain", self.request(bad, self.new))
            self.assertEqual(self.saved.read_bytes(), self.new)
        with (
            patch.object(records.os, "replace", side_effect=OSError()),
            self.assertRaises(OSError),
        ):
            self.access("save-chain", self.request(self.issue(0, 75), self.new))
        self.assertEqual(self.saved.read_bytes(), self.new)
        self.assertFalse(list(self.store.glob(".pending-*")))
        self.assertEqual(self.record.read_bytes(), self.wrapped)

    def test_initial_publication_and_rejection_of_corrupt_saved_files(self) -> None:
        self.record.unlink()
        message = json.loads(self.request(self.new, None))
        message["expected"] = None
        message["record"] = base64.b64encode(self.wrapped).decode()
        self.access("put", json.dumps(message).encode())
        self.assertEqual(self.record.read_bytes(), self.wrapped)
        self.assertEqual(self.saved.read_bytes(), self.new)
        with patch.object(records.os, "replace") as replace:
            self.access("save-chain", self.request(self.new, self.new))
            replace.assert_not_called()
        self.saved.write_bytes(self.new + b"unexpected")
        with self.assertRaises(ValueError):
            self.access("get-current")
        self.saved.unlink()
        self.saved.symlink_to(self.record)
        with self.assertRaises(ValueError):
            self.access("get-current")

    def test_wrong_identity_cannot_replace_the_recovered_chain(self) -> None:
        self.workspace.mkdir()
        state.restore(self.workspace, self.snapshot(), environment="production")
        with self.assertRaises(ValueError):
            remote.restore_public_chain(
                self.workspace, self.issue(-1, 60, other_key=True)
            )
        self.assertEqual(
            (
                self.workspace / "config/live" / acme.HOSTNAME / "fullchain.pem"
            ).read_bytes(),
            self.old,
        )

    def test_recreation_does_not_send_old_chain_to_new_issuance(self) -> None:
        self.access("save-chain", self.request(self.new, None))
        new_record = self.wrapped + b"\n"
        self.key = ec.generate_private_key(ec.SECP256R1())
        replacement = self.issue(-1, 75)
        new_state = self.snapshot(replacement)

        def exchange(
            command: list[str], request: bytes, *, limit: int = state.LIMIT
        ) -> bytes:
            if command[0].endswith("-record"):
                return self.access(command[1], request)
            self.assertEqual(
                command, ["/usr/local/sbin/trust-kms-acme-state", "production"]
            )
            self.assertIsNone(json.loads(request)["state"])
            self.assertIsNone(json.loads(request)["fullchain"])
            return new_state

        with (
            patch.object(operator, "require_store", return_value=self.root),
            patch.object(operator, "exchange", side_effect=exchange),
            patch.object(operator, "crypt", side_effect=[new_record, new_state]),
            patch.object(
                operator.secrets, "recover_bundle", return_value=b"public-dummy-token"
            ),
            patch("builtins.print"),
        ):
            operator.operate(
                "recreate",
                "test@example.org",
                "/wrap",
                "/unwrap",
                environment="production",
            )
        self.assertEqual(self.record.read_bytes(), new_record)
        self.assertEqual(
            records.chain_path(self.record, new_record).read_bytes(), replacement
        )
        self.assertEqual(self.saved.read_bytes(), self.new)

    def test_recreation_selects_new_chain_only_after_record_commit(self) -> None:
        self.access("save-chain", self.request(self.new, None))
        new_record = self.wrapped + b"\n"
        other = self.issue(-1, 70, other_key=True)
        message = json.loads(self.request(other, self.new))
        message["record"] = base64.b64encode(new_record).decode()
        request = json.dumps(message).encode()
        with (
            patch.object(records, "publish", side_effect=OSError()),
            self.assertRaises(OSError),
        ):
            self.access("put", request)
        self.assertEqual(self.record.read_bytes(), self.wrapped)
        self.assertEqual(
            base64.b64decode(json.loads(self.access("get-current"))["fullchain"]),
            self.new,
        )
        self.access("put", request)
        self.assertEqual(
            base64.b64decode(json.loads(self.access("get-current"))["fullchain"]), other
        )
        with self.assertRaises(ValueError):
            self.access("save-chain", self.request(self.new, self.new))
        self.assertEqual(self.saved.read_bytes(), self.new)

    def test_scheduled_renewal_requires_verified_hook_output(self) -> None:
        seed = self.snapshot(self.new)
        successor = self.issue(0, 78)
        request = {
            "mode": "certbot",
            "email": "test@example.org",
            "state": base64.b64encode(seed).decode(),
            "token": base64.b64encode(b"public-dummy-token").decode(),
            "fullchain": base64.b64encode(self.new).decode(),
        }
        live = self.workspace / "config/live" / acme.HOSTNAME

        def certbot(command: list[str], **kwargs: object) -> None:
            self.assertIn("renew", command)
            self.assertNotIn("--force-renewal", command)
            self.assertIn("--no-directory-hooks", command)
            self.assertEqual(
                command[command.index("--deploy-hook") + 1], remote.DEPLOY_HOOK
            )
            if scenario == "reuse":
                return
            (live / "cert.pem").write_bytes(
                acme.public_leaf(successor).public_bytes(PEM)
            )
            (live / "fullchain.pem").write_bytes(successor)
            if scenario == "missing":
                return
            with patch.dict(
                hook.os.environ,
                {
                    "RENEWED_LINEAGE": str(live)
                    if scenario != "lineage"
                    else "/unexpected",
                    "RENEWED_DOMAINS": acme.HOSTNAME,
                },
            ):
                if scenario == "lineage":
                    with self.assertRaises(ValueError):
                        hook.deploy(self.workspace)
                    return
                hook.deploy(self.workspace)
            if scenario == "mismatch":
                (self.workspace / "deployed.pem").write_bytes(self.new)
            if scenario == "account":
                (
                    self.workspace / "config/accounts/example/private_key.json"
                ).write_bytes(b"changed")
            config = self.workspace / "config/renewal" / f"{acme.HOSTNAME}.conf"
            with config.open("a") as out:
                out.write(f"renew_hook = {remote.DEPLOY_HOOK}\n")
                if scenario == "injected":
                    out.write("pre_hook = /unexpected\n")

        for scenario in (
            "reuse",
            "due",
            "lineage",
            "missing",
            "mismatch",
            "injected",
            "account",
            "init",
            "staging",
            "policy-change",
        ):
            output, errors = io.BytesIO(), io.StringIO()
            data = (
                request
                if scenario != "init"
                else {**request, "state": None, "fullchain": None}
            )
            if scenario == "policy-change":
                data = {**request, "mode": "verify-only"}
            argv = [
                "remote",
                "staging" if scenario == "staging" else "production",
                "scheduled",
            ]
            with (
                self.subTest(scenario=scenario),
                patch.object(acme, "PRODUCTION_RENEWAL_PAUSED", False),
                patch.object(remote.sys, "argv", argv),
                patch.object(
                    remote.sys,
                    "stdin",
                    Mock(buffer=io.BytesIO(json.dumps(data).encode())),
                ),
                patch.object(remote.sys, "stdout", Mock(buffer=output)),
                patch.object(remote.sys, "stderr", errors),
                patch.object(remote, "WORKSPACE", self.workspace),
                patch.object(acme, "RAM_ROOT", self.root),
                patch.object(acme, "require_coordinator_hardening"),
                patch.object(acme, "require_noswap_mount"),
                patch.object(remote.resource, "setrlimit"),
                patch.object(remote.os, "umask"),
                patch.object(
                    remote,
                    "subprocess",
                    Mock(
                        wraps=subprocess,
                        run=certbot,
                        TimeoutExpired=subprocess.TimeoutExpired,
                        CalledProcessError=subprocess.CalledProcessError,
                    ),
                ),
            ):
                expected = {"reuse": self.new, "due": successor}.get(scenario, b"")
                self.assertEqual(remote.main(), 0 if expected else 1, errors.getvalue())
                self.assertEqual(output.getvalue(), expected)
                self.assertNotIn("public-dummy-token", errors.getvalue())
                self.assertFalse(self.workspace.exists())

    def test_observe_chain_uses_no_lock_and_requires_the_selected_identity(
        self,
    ) -> None:
        self.access("save-chain", self.request(self.new, None))
        record = str(records.digest(self.wrapped)).encode()
        with patch.object(
            records.fcntl, "flock", side_effect=AssertionError("reader took lock")
        ):
            self.assertEqual(self.access("observe-chain", record), self.new)
            with self.assertRaises(ValueError):
                self.access("observe-chain", b"wrong")
            with patch.object(
                records,
                "current_bytes",
                side_effect=[self.wrapped, self.new, b"changed"],
            ):
                with self.assertRaises(ValueError):
                    self.access("observe-chain", record)

    def test_interrupted_publication_retries_without_another_order(self) -> None:
        self.access("save-chain", self.request(self.new, None))
        candidate = self.issue(0, 85)
        record = str(records.digest(self.wrapped))
        pending = records.pending_path(record, self.new)
        fallback = self.root / pending.name
        data = dict(
            instance="active",
            record=record,
            state="opaque",
            email="test",
            token="dummy",
        )
        lock = os.open(self.store, os.O_DIRECTORY | os.O_RDONLY)
        self.addCleanup(os.close, lock)

        def issue(command: list[str], **kwargs: object) -> SimpleNamespace:
            # A status reader has the directory lock when the job finishes.
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return SimpleNamespace(stdout=candidate)

        with (
            patch.object(
                records.os,
                "fstat",
                return_value=SimpleNamespace(st_uid=0, st_mode=0o40700),
            ),
            patch.object(renewal, "active"),
            patch.object(renewal, "reconcile") as reconcile,
            patch.object(renewal, "subprocess", Mock(wraps=subprocess)) as jobs,
            patch.object(acme, "PRODUCTION_RENEWAL_PAUSED", False),
            patch("builtins.print"),
        ):
            jobs.run.side_effect = issue
            with self.assertRaises(BlockingIOError):
                renewal.renew(data)
            fcntl.flock(lock, fcntl.LOCK_UN)
            self.assertEqual(pending.read_bytes(), candidate)
            self.assertEqual(self.saved.read_bytes(), self.new)
            self.assertEqual(renewal.renew(data), "publication-retry")
            self.assertFalse(pending.exists())
            self.assertEqual(self.saved.read_bytes(), candidate)
            reconcile.assert_called_with("active", candidate)
            jobs.run.assert_called_once()

            # If even the first SD write fails, preserve the public result
            # for the next check in the same authorization's protected RAM.
            self.saved.write_bytes(self.new)
            store_chain = records.save_chain

            def unavailable(path: Path, chain: bytes, previous: bytes | None) -> None:
                if path == pending:
                    raise OSError("SD unavailable")
                store_chain(path, chain, previous)

            jobs.run.reset_mock()
            jobs.run.side_effect = None
            jobs.run.return_value = SimpleNamespace(stdout=candidate)
            with (
                patch.object(records, "save_chain", side_effect=unavailable),
                self.assertRaises(OSError),
            ):
                renewal.renew(data)
            self.assertEqual(fallback.read_bytes(), candidate)
            self.assertFalse(pending.exists())
            self.assertEqual(renewal.renew(data), "publication-retry")
            self.assertFalse(fallback.exists())
            self.assertEqual(self.saved.read_bytes(), candidate)
            jobs.run.assert_called_once()

    def test_recovery_promotes_only_a_valid_pending_chain_for_the_exact_pair(
        self,
    ) -> None:
        self.access("save-chain", self.request(self.new, None))
        record = str(records.digest(self.wrapped))
        candidate = self.issue(0, 85)
        for identity, saved in (("stale", self.new), (record, self.old)):
            records.pending_path(identity, saved).write_bytes(candidate)
        self.access("recover-current")
        self.assertEqual(self.saved.read_bytes(), self.new)
        pending = records.pending_path(record, self.new)
        pending.write_bytes(self.issue(0, 85, other_key=True))
        with self.assertRaises(ValueError):
            self.access("recover-current")
        self.assertEqual(self.saved.read_bytes(), self.new)
        pending.write_bytes(candidate)
        with self.assertRaisesRegex(ValueError, "identity changed"):
            self.access("recover-current", b"superseded")
        self.access("status")
        self.access("get-current")
        self.assertEqual(self.saved.read_bytes(), self.new)
        self.access("recover-current")
        self.assertEqual(self.saved.read_bytes(), candidate)
        self.assertFalse(pending.exists())
        self.assertEqual(self.record.read_bytes(), self.wrapped)

    def test_interrupted_reload_is_retried_before_certbot_reuse(self) -> None:
        self.access("save-chain", self.request(self.new, None))
        candidate = self.issue(0, 85)
        old_id = renewal.fingerprint(acme.public_leaf(self.new))
        new_id = renewal.fingerprint(acme.public_leaf(candidate))
        data = {
            "instance": "authorized",
            "record": str(records.digest(self.wrapped)),
            "state": "opaque",
            "email": "test@example.org",
            "token": "private",
        }
        live = {
            "instance": data["instance"],
            "tls_state": "active",
            "fingerprint": old_id,
        }
        reloads: list[dict[str, object]] = []
        checks: list[bytes] = []

        def control(action: str, **fields: object) -> dict[str, object]:
            if action == "reload-tls":
                self.assertEqual(self.saved.read_bytes(), candidate)
                self.assertEqual(
                    fields,
                    {
                        "expected_instance": data["instance"],
                        "expected_fingerprint": old_id,
                        "certificate": base64.b64encode(candidate).decode(),
                    },
                )
                reloads.append(fields)
                if len(reloads) == 1:
                    raise ConnectionError()
                live["fingerprint"] = new_id
            return dict(live)

        def job(
            command: list[str], *, input: bytes, **kwargs: object
        ) -> SimpleNamespace:
            self.assertEqual(
                command,
                ["/usr/local/sbin/trust-kms-acme-state", "production", "scheduled"],
            )
            request = json.loads(input)
            self.assertEqual(
                set(request), {"email", "token", "state", "fullchain", "mode"}
            )
            self.assertEqual(request["mode"], "certbot")
            chain = base64.b64decode(request["fullchain"])
            self.assertEqual(
                renewal.fingerprint(acme.public_leaf(chain)), live["fingerprint"]
            )
            checks.append(chain)
            return SimpleNamespace(stdout=candidate)

        with (
            patch.object(
                records.os,
                "fstat",
                return_value=SimpleNamespace(st_uid=0, st_mode=0o40700),
            ),
            patch.object(acme, "PRODUCTION_RENEWAL_PAUSED", False),
            patch.object(renewal, "listener", side_effect=control),
            patch.object(renewal, "served", side_effect=lambda: live["fingerprint"]),
            patch.object(renewal, "subprocess", Mock(wraps=subprocess, run=job)),
            patch("builtins.print"),
        ):
            with self.assertRaises(ConnectionError):
                renewal.renew(data)
            self.assertEqual(live["fingerprint"], old_id)
            self.assertEqual(self.saved.read_bytes(), candidate)
            self.assertEqual(renewal.renew(data), "certbot")
            self.assertEqual(renewal.renew(data), "certbot")
            self.assertEqual(live["fingerprint"], new_id)
            self.assertEqual(self.record.read_bytes(), self.wrapped)
            self.assertEqual(len(reloads), 2)
            self.assertEqual(checks, [self.new, candidate, candidate])
            live["instance"] = "restarted"
            with self.assertRaises(ValueError):
                renewal.renew(data)
            live["instance"] = data["instance"]
            with self.assertRaises(ValueError):
                renewal.renew({**data, "record": "recreated"})
            with (
                patch.object(renewal, "served", return_value=old_id),
                self.assertRaises(ValueError),
            ):
                renewal.renew(data)
            self.assertEqual(len(checks), 3)

    def test_rollout_hold_validates_existing_production_certificates_without_certbot(
        self,
    ) -> None:
        seed = self.snapshot()
        token = b"public-dummy-token"
        with (
            patch.object(acme, "PRODUCTION_RENEWAL_PAUSED", True),
            patch.object(operator, "exchange", return_value=self.new) as exchange,
        ):
            operator.remote(
                "test@example.org",
                token,
                seed,
                saved=self.new,
                environment="production",
            )
            command, raw = exchange.call_args.args
            self.assertEqual(
                command,
                ["/usr/local/sbin/trust-kms-acme-state", "production", "verify-only"],
            )
        for args, paused, expired in (
            (["production", "verify-only"], True, False),
            (["production", "verify-only"], False, False),
            (["production"], True, False),
            (["production", "scheduled"], True, False),
            (["production"], True, True),
            (["production", "scheduled"], True, True),
        ):
            request = json.loads(raw)
            if "scheduled" in args:
                request["mode"] = "verify-only"
            if expired:
                request["fullchain"] = base64.b64encode(self.old).decode()
            output, errors = io.BytesIO(), io.StringIO()
            runner = Mock(
                TimeoutExpired=subprocess.TimeoutExpired,
                CalledProcessError=subprocess.CalledProcessError,
            )
            with (
                self.subTest(args=args, paused=paused, expired=expired),
                patch.object(acme, "PRODUCTION_RENEWAL_PAUSED", paused),
                patch.object(remote.sys, "argv", ["remote", *args]),
                patch.object(
                    remote.sys,
                    "stdin",
                    Mock(buffer=io.BytesIO(json.dumps(request).encode())),
                ),
                patch.object(remote.sys, "stdout", Mock(buffer=output)),
                patch.object(remote.sys, "stderr", errors),
                patch.object(remote, "WORKSPACE", self.workspace),
                patch.object(acme, "RAM_ROOT", self.root),
                patch.object(acme, "require_coordinator_hardening"),
                patch.object(acme, "require_noswap_mount"),
                patch.object(remote.resource, "setrlimit"),
                patch.object(remote.os, "umask"),
                patch.object(remote, "subprocess", runner),
                patch.object(
                    acme, "certbot_command", side_effect=AssertionError()
                ) as build,
            ):
                self.assertEqual(remote.main(), int(expired), errors.getvalue())
                self.assertEqual(output.getvalue(), b"" if expired else self.new)
                self.assertIn("renewal paused", errors.getvalue())
                build.assert_not_called()
                runner.run.assert_not_called()
                self.assertFalse(self.workspace.exists())
