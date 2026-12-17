"""Public inventory checks with disposable files and no private submodule."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import yaml

from homelab import secret_inventory as inventory

GENERATE = {"method": "generate", "format": "base64url", "bytes": 32}
DERIVE = {
    "method": "derive",
    "algorithm": "htpasswd-bcrypt",
    "source": "pi/zot/password",
    "username": "publisher",
    "cost": 12,
}
CERTIFICATE = {
    "method": "certificate",
    "issuer": "production",
    "dnsNames": ["example.org", "*.example.org"],
}
TRANSIT = {"method": "transit", "type": "aes256-gcm96"}
PASSWORD = "workload-kv/pi/zot/password"


class SecretInventoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.public = self.root / "secrets"
        self.public.mkdir()
        (self.root / "consumer.py").touch()
        self.manifest = self.public / "manifest.json"
        self.record = {
            "key_id": "homelab/v1/pi/talos/bootstrap/r1",
            "root_key": "golden-1",
            "file": "wrapped/pi-talos-bootstrap.json",
        }
        self.records(self.record)
        self.password = self.write(PASSWORD, GENERATE)

    def records(self, *records: dict[str, str]) -> None:
        self.manifest.write_text(
            json.dumps({"format": "homelab-wrapped-manifest-v1", "records": records})
        )

    def write(
        self,
        name: str,
        provision: object,
        recovery: str = "snapshot",
        /,
        **changes: object,
    ) -> Path:
        declaration = {
            "description": "Test entry",
            "provision": provision,
            "recovery": {"method": recovery},
            "usedBy": ["consumer.py"],
            **changes,
        }
        path = self.public / "openbao" / (name + ".yaml")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(declaration))
        return path

    def test_validate_repository(self) -> None:
        result = subprocess.run(
            [
                "make",
                "--no-print-directory",
                "-C",
                "secrets",
                "validate",
                f"HSM_VENV={sys.prefix}",
            ],
            cwd=inventory.ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(
            result.stdout, r"^PASS  \d+ wrapped records, \d+ OpenBao declarations\n$"
        )

    def test_load_all_methods_and_sort_dependencies_before_consumers(self) -> None:
        verifier = "workload-kv/pi/zot/htpasswd"  # sorts before password
        self.write(verifier, DERIVE, "rederive")
        self.write("workload-kv/pi/web/tls", CERTIFICATE, "reissue")
        self.write("transit/talos-pi", TRANSIT)
        self.assertFalse((self.public / "wrapped").exists())
        loaded = inventory.load_inventory(self.root)
        self.assertEqual(loaded.wrapped[0].file, self.record["file"])
        entries = loaded.openbao
        self.assertEqual(
            entries[PASSWORD].provision, inventory.Generate("base64url", 32)
        )
        self.assertLess(list(entries).index(PASSWORD), list(entries).index(verifier))
        self.assertEqual(
            entries[verifier].provision,
            inventory.Derive("htpasswd-bcrypt", "pi/zot/password", "publisher", 12),
        )
        self.assertEqual(entries["workload-kv/pi/web/tls"].used_by, ("consumer.py",))
        self.assertEqual(entries["transit/talos-pi"].recovery, "snapshot")

    def test_bad_wrapped_records(self) -> None:
        for change in (
            {"file": "../wrapped/key.json"},
            {"file": "wrapped/../key.json"},
            {"file": "wrapped/*.json"},
            {"file": "openbao/key.json"},
            {"root_key": ""},
            {"key_id": "invalid"},
            {"checksum": "unexpected"},
        ):
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(ValueError, "manifest.json"),
            ):
                self.records(self.record | change)
                inventory.load_inventory(self.root)

    def test_repeated_wrapped_file_id_and_json_field(self) -> None:
        for change in (
            {"file": "wrapped/b.json"},
            {"key_id": "homelab/v1/other/talos/bootstrap/r1"},
        ):
            self.records(self.record, self.record | change)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                inventory.load_inventory(self.root)
        self.manifest.write_text('{"records":[],"records":[]}')
        with self.assertRaisesRegex(ValueError, "duplicate JSON key records"):
            inventory.load_inventory(self.root)

    def test_malformed_yaml_and_repeated_fields(self) -> None:
        original = self.password.read_text()
        for content in (
            original + "description: second\n",
            original.replace("bytes: 32", "bytes: 31\n  bytes: 32"),
            original + "---\n{}\n",
            "bad: [syntax",
            "!!python/object:unknown {}",
            "!!map [1]",
            "description: !!int invalid",
            "true: bad-key",
            "- list",
            "",
        ):
            with (
                self.subTest(content=content),
                self.assertRaisesRegex(ValueError, "password.yaml"),
            ):
                self.password.write_text(content)
                inventory.load_inventory(self.root)

    def test_cli_reports_the_file_and_error_without_dumping_values(self) -> None:
        for content in (
            "description: !!int sensitive-fixture",
            "description: [sensitive-fixture",
            "description: sensitive-fixture",
        ):
            self.password.write_text(content)
            output, errors = io.StringIO(), io.StringIO()
            with (
                self.subTest(content=content),
                redirect_stdout(output),
                redirect_stderr(errors),
            ):
                self.assertEqual(inventory.main(self.root), 1)
                self.assertEqual(output.getvalue(), "")
                self.assertIn(
                    f"FAIL  secrets/openbao/{PASSWORD}.yaml", errors.getvalue()
                )
                self.assertNotIn("sensitive-fixture", errors.getvalue())

    def test_invalid_declaration_fields_and_consumers(self) -> None:
        private = self.public / "wrapped"
        private.mkdir()
        (private / "record.json").touch()
        (self.root / "alias.py").symlink_to(self.root / "consumer.py")
        for changes in (
            {"description": " "},
            {"value": "sensitive-fixture"},
            {"recovery": {"method": "snapshot", "extra": True}},
            {"recovery": "snapshot"},
            {"usedBy": list[str]()},
            {"usedBy": "consumer.py"},
            {"usedBy": [False]},
            {"usedBy": ["consumer.py", "consumer.py"]},
            {"usedBy": ["missing.py"]},
            {"usedBy": ["alias.py"]},
            {"usedBy": ["/etc/hosts"]},
            {"usedBy": ["../consumer.py"]},
            {"usedBy": ["secrets/wrapped/record.json"]},
        ):
            with self.subTest(changes=changes):
                self.write(PASSWORD, GENERATE, **changes)
                with self.assertRaisesRegex(ValueError, "password.yaml") as error:
                    inventory.load_inventory(self.root)
                self.assertNotIn("sensitive-fixture", str(error.exception))

    def test_invalid_methods_parameters_and_recovery(self) -> None:
        for provision, recovery, field in (
            (None, "snapshot", "method"),
            ({"method": "operator-input"}, "snapshot", "method"),
            (GENERATE | {"bytes": True}, "snapshot", "bytes"),
            (GENERATE | {"bytes": 0}, "snapshot", "bytes"),
            (GENERATE | {"format": "base64"}, "snapshot", "format"),
            (GENERATE | {"value": "secret"}, "snapshot", "value"),
            (GENERATE, "rederive", "recovery.method"),
            (DERIVE | {"source": "../pi/password"}, "rederive", "source"),
            (DERIVE | {"source": PASSWORD}, "rederive", "source"),
            (DERIVE | {"cost": 18}, "rederive", "cost"),
            (DERIVE | {"cost": 4.5}, "rederive", "cost"),
            (DERIVE | {"username": "bad:name"}, "rederive", "username"),
            (DERIVE | {"algorithm": "other"}, "rederive", "algorithm"),
            (DERIVE, "snapshot", "recovery.method"),
            (CERTIFICATE | {"issuer": ""}, "reissue", "issuer"),
            (CERTIFICATE | {"dnsNames": []}, "reissue", "dnsNames"),
            (CERTIFICATE | {"dnsNames": ["bad..host"]}, "reissue", "dnsNames"),
            (CERTIFICATE | {"dnsNames": ["foo.*.org"]}, "reissue", "dnsNames"),
            (
                CERTIFICATE | {"dnsNames": ["Host.org", "host.org"]},
                "reissue",
                "dnsNames",
            ),
            (CERTIFICATE, "snapshot", "recovery.method"),
            (TRANSIT, "snapshot", "method"),
        ):
            with (
                self.subTest(provision=provision, recovery=recovery),
                self.assertRaisesRegex(ValueError, field),
            ):
                self.write("workload-kv/pi/example/entry", provision, recovery)
                inventory.load_inventory(self.root)

    def test_invalid_transit_declarations(self) -> None:
        for provision, recovery in (
            (GENERATE, "snapshot"),
            (TRANSIT, "reissue"),
            (TRANSIT | {"type": "rsa"}, "snapshot"),
        ):
            with (
                self.subTest(provision=provision),
                self.assertRaisesRegex(ValueError, "talos-pi.yaml"),
            ):
                self.write("transit/talos-pi", provision, recovery)
                inventory.load_inventory(self.root)

    def test_noncanonical_declaration_paths(self) -> None:
        for key in (
            "kv/pi/zot/key",
            "workload-kv/data/pi/zot",
            "workload-kv/pi/*",
            "transit/keys/name",
        ):
            with self.subTest(key=key):
                path = self.write(key, GENERATE)
                with self.assertRaises(ValueError):
                    inventory.load_inventory(self.root)
                path.unlink()
        self.password.with_name("link.yaml").symlink_to(self.manifest)
        with self.assertRaisesRegex(ValueError, "symlink"):
            inventory.load_inventory(self.root)

    def test_missing_source_and_cycles(self) -> None:
        self.write("workload-kv/pi/zot/a", DERIVE | {"source": "pi/zot/b"}, "rederive")
        with self.assertRaisesRegex(ValueError, "source.*pi/zot/b"):
            inventory.load_inventory(self.root)
        for source in ("pi/zot/b", "pi/zot/a"):
            self.write("workload-kv/pi/zot/b", DERIVE | {"source": source}, "rederive")
            with (
                self.subTest(source=source),
                self.assertRaisesRegex(ValueError, "cycle"),
            ):
                inventory.load_inventory(self.root)

    def test_bcrypt_requires_a_generated_password_that_fits(self) -> None:
        self.write("workload-kv/pi/zot/verifier", DERIVE, "rederive")
        self.write(PASSWORD, CERTIFICATE, "reissue")
        with self.assertRaisesRegex(ValueError, "generated password"):
            inventory.load_inventory(self.root)
        for encoding, limit in (("hex", 36), ("base64url", 54)):
            self.write(PASSWORD, GENERATE | {"format": encoding, "bytes": limit})
            inventory.load_inventory(self.root)
            self.write(PASSWORD, GENERATE | {"format": encoding, "bytes": limit + 1})
            with self.assertRaisesRegex(ValueError, "72-byte"):
                inventory.load_inventory(self.root)
