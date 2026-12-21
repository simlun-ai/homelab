"""Public inventory checks with disposable files and no private submodule."""

import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import yaml

from homelab import openbao_inventory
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
    "issuer": "letsencrypt-production",
    "dnsNames": ["example.org", "*.example.org"],
}
TRANSIT = {"method": "transit", "type": "aes256-gcm96"}
PASSWORD = "workload-kv/pi/zot/password"
VERIFIER = "workload-kv/pi/zot/htpasswd"  # sorts before password
CONSUMER = "scripts/consumer.py"
PUBLISHER = "scripts/trust_certificates.py"
KMS_REGISTRY = "clusters/trust/tofu-workload/talos-kms.json"


def marker(key: str) -> str:
    return f"# OpenBao declaration: secrets/openbao/{key}.yaml\n"


class SecretInventoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.public = self.root / "secrets"
        self.public.mkdir()
        self.consumer = self.root / CONSUMER
        self.consumer.parent.mkdir()
        self.consumer.write_text(marker(PASSWORD))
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
            "usedBy": [CONSUMER],
            **changes,
        }
        path = self.public / "openbao" / (name + ".yaml")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(declaration))
        return path

    def add_verifier(self, password: object = GENERATE) -> None:
        self.write(
            PASSWORD, password, usedBy=[CONSUMER, f"secrets/openbao/{VERIFIER}.yaml"]
        )
        verifier = self.write(VERIFIER, DERIVE, "rederive")
        verifier.write_text(marker(PASSWORD) + verifier.read_text())
        self.consumer.write_text(marker(PASSWORD) + marker(VERIFIER))

    def add_certificate(self, key: str) -> None:
        self.write(key, CERTIFICATE, "reissue", usedBy=[PUBLISHER])
        with (self.root / PUBLISHER).open("a") as out:
            out.write(marker(key))

    def add_kms(self, *clusters: str) -> Path:
        path = self.root / KMS_REGISTRY
        path.parent.mkdir(parents=True, exist_ok=True)
        registrations: dict[str, object] = {}
        records = [self.record]
        for cluster in clusters:
            key = f"transit/talos-{cluster}"
            for version in (1, 3):
                record = inventory.TransitCheck(f"talos-{cluster}", version).record
                records.append(
                    {
                        "key_id": record.key_id,
                        "root_key": record.root_key,
                        "file": record.file,
                    }
                )
            self.write(
                key,
                TRANSIT,
                recovery={"method": "snapshot", "requiredVersions": [1, 3]},
                usedBy=[KMS_REGISTRY],
            )
            registrations[cluster] = {
                "declaredIn": f"secrets/openbao/{key}.yaml",
                "nodes": {},
            }
        self.records(*records)
        path.write_text(json.dumps({"clusters": registrations}))
        return path

    def test_require_one_independent_check_record_per_registered_version(self) -> None:
        self.add_kms("pi", "metal")
        loaded = inventory.load_inventory(self.root)
        self.assertEqual(
            {(c.name, c.version) for c in loaded.kms_checks()},
            {("talos-pi", 1), ("talos-pi", 3), ("talos-metal", 1), ("talos-metal", 3)},
        )
        self.records(self.record)
        with self.assertRaisesRegex(
            ValueError, "transit-check-.*-v1-r1.json.*manifest.json"
        ):
            inventory.load_inventory(self.root)

    def make(self, *args: str) -> str:
        result = subprocess.run(
            [
                "make",
                "--no-print-directory",
                "-C",
                "secrets",
                *args,
                f"HOMELAB_VENV={sys.prefix}",
            ],
            cwd=inventory.ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_validate_repository(self) -> None:
        self.assertRegex(
            self.make("validate"),
            r"^PASS  \d+ wrapped records, \d+ OpenBao declarations\n$",
        )

    def test_list_both_stores_from_the_repository(self) -> None:
        public = inventory.load_inventory()
        compact = self.make("list").splitlines()
        rows = [re.split(r"  +", line) for line in compact]
        self.assertEqual(rows[0], ["STORE", "ID OR PATH", "PROVISION", "RECOVERY"])
        self.assertEqual(
            rows[1:],
            [
                ["wrapped", record.key_id, "wrap", f"unwrap ({record.root_key})"]
                for record in public.wrapped
            ]
            + [
                ["openbao", path, entry.provision.method, entry.recovery]
                for path, entry in public.openbao.items()
            ],
        )
        start = 1 + len(public.wrapped)
        expected = compact[:start]
        for row, entry in zip(compact[start:], public.openbao.values(), strict=True):
            expected.extend((row, f"  {entry.description}", "  usedBy"))
            expected.extend(f"    {file}" for file in entry.used_by)
        self.assertEqual(self.make("list", "VERBOSE=1").splitlines(), expected)

    def test_list_validates_before_printing_any_rows(self) -> None:
        self.consumer.write_text("")
        for args in (["list"], ["list", "--verbose"]):
            output, errors = io.StringIO(), io.StringIO()
            with (
                self.subTest(args=args),
                redirect_stdout(output),
                redirect_stderr(errors),
            ):
                self.assertEqual(inventory.main(self.root, args), 1)
                self.assertEqual(output.getvalue(), "")
                self.assertIn(CONSUMER, errors.getvalue())

    def test_verbose_description_cannot_insert_rows_or_terminal_commands(self) -> None:
        self.write(
            PASSWORD, GENERATE, description="A description\nwrapped  fake\x1b[2J"
        )
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(inventory.main(self.root, ["list", "--verbose"]), 0)
        self.assertIn(r"A description\nwrapped  fake\x1b[2J", output.getvalue())

    def test_load_all_methods_and_sort_dependencies_before_consumers(self) -> None:
        self.add_verifier()
        self.add_certificate("workload-kv/pi/web/tls")
        self.add_kms("pi")
        self.assertFalse((self.public / "wrapped").exists())
        loaded = inventory.load_inventory(self.root)
        self.assertEqual(loaded.wrapped[0].file, self.record["file"])
        entries = loaded.openbao
        self.assertEqual(
            entries[PASSWORD].provision, inventory.Generate("base64url", 32)
        )
        self.assertLess(list(entries).index(PASSWORD), list(entries).index(VERIFIER))
        self.assertEqual(
            entries[VERIFIER].provision,
            inventory.Derive("htpasswd-bcrypt", "pi/zot/password", "publisher", 12),
        )
        self.assertEqual(entries["workload-kv/pi/web/tls"].used_by, (PUBLISHER,))
        self.assertEqual(entries["transit/talos-pi"].recovery, "snapshot")
        self.assertEqual(
            entries["transit/talos-pi"].provision,
            inventory.Transit("aes256-gcm96", (1, 3)),
        )

    def test_check_and_seed_policies_follow_declarations_across_clusters(self) -> None:
        self.add_verifier()
        self.write("workload-kv/metal/service/token", GENERATE)
        self.add_certificate("workload-kv/backup/web/tls")
        self.add_kms("pi")
        with self.consumer.open("a") as out:
            out.write(marker("workload-kv/metal/service/token"))
        check, seed = openbao_inventory.policies(inventory.load_inventory(self.root))
        self.assertEqual(
            check.splitlines(),
            [
                'path "transit/keys/talos-pi" { capabilities = ["read"] }',
                'path "workload-kv/metadata/backup/web/tls" { capabilities = ["read"] }',
                'path "workload-kv/metadata/metal/service/token" { capabilities = ["read"] }',
                'path "workload-kv/metadata/pi/zot/htpasswd" { capabilities = ["read"] }',
                'path "workload-kv/metadata/pi/zot/password" { capabilities = ["read"] }',
            ],
        )
        self.assertEqual(
            seed.splitlines(),
            [
                'path "workload-kv/metadata/metal/service/token" { capabilities = ["read"] }',
                'path "workload-kv/data/metal/service/token" { capabilities = ["create"] }',
                'path "workload-kv/metadata/pi/zot/htpasswd" { capabilities = ["read"] }',
                'path "workload-kv/data/pi/zot/htpasswd" { capabilities = ["create"] }',
                'path "workload-kv/metadata/pi/zot/password" { capabilities = ["read"] }',
                'path "workload-kv/data/pi/zot/password" { capabilities = ["create", "read"] }',
            ],
        )

    def test_removing_last_seedable_entry_renders_a_policy_without_grants(self) -> None:
        self.password.unlink()
        self.consumer.unlink()
        self.add_kms("pi")
        _, seed = openbao_inventory.policies(inventory.load_inventory(self.root))
        self.assertEqual(seed, "# No generated or derived entries\n")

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
        (self.root / "alias.py").symlink_to(self.consumer)
        for changes in (
            {"description": " "},
            {"value": "sensitive-fixture"},
            {"recovery": {"method": "snapshot", "extra": True}},
            {"recovery": "snapshot"},
            {"recovery": {"method": "snapshot", "requiredVersions": [1]}},
            {"usedBy": list[str]()},
            {"usedBy": CONSUMER},
            {"usedBy": [False]},
            {"usedBy": [CONSUMER, CONSUMER]},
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
            (CERTIFICATE | {"issuer": "letsencrypt-staging"}, "reissue", "issuer"),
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

    def test_certificate_requires_a_safe_service_and_tls_path(self) -> None:
        for path in ("web", "web/key", "web/extra/tls", "UPPER/tls", "a_b/tls"):
            key = f"workload-kv/pi/{path}"
            file = self.write(key, CERTIFICATE, "reissue")
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(ValueError, "<cluster>/<service>/tls"),
            ):
                inventory.load_inventory(self.root)
            file.unlink()

    def test_certificate_publisher_name_must_fit_the_helm_limit(self) -> None:
        self.add_certificate(f"workload-kv/pi/{'a' * 45}/tls")
        inventory.load_inventory(self.root)
        self.add_certificate(f"workload-kv/pi/{'a' * 46}/tls")
        with self.assertRaisesRegex(ValueError, "exceeds 53"):
            inventory.load_inventory(self.root)

    def test_certificate_publisher_collision_across_clusters(self) -> None:
        self.add_certificate("workload-kv/lab-east/web/tls")
        self.add_certificate("workload-kv/lab/east-web/tls")
        with self.assertRaisesRegex(ValueError, "cert-lab-east-web"):
            inventory.load_inventory(self.root)

    def test_certificate_requires_publisher_link_even_with_other_consumers(
        self,
    ) -> None:
        key = "workload-kv/pi/web/tls"
        self.write(key, CERTIFICATE, "reissue")
        self.consumer.write_text(marker(PASSWORD) + marker(key))
        with self.assertRaisesRegex(ValueError, "trust_certificates.py to usedBy"):
            inventory.load_inventory(self.root)

    def test_publisher_link_cannot_point_to_a_generated_secret(self) -> None:
        key = "workload-kv/pi/web/tls"
        self.add_certificate(key)
        self.write(key, GENERATE, usedBy=[PUBLISHER])
        with self.assertRaisesRegex(ValueError, "only certificates"):
            inventory.load_inventory(self.root)

    def test_invalid_transit_declarations(self) -> None:
        self.add_kms("pi")
        for provision, recovery in (
            (TRANSIT | {"method": "generate"}, "snapshot"),
            (TRANSIT, "reissue"),
            (TRANSIT | {"type": "rsa"}, "snapshot"),
        ):
            with (
                self.subTest(provision=provision),
                self.assertRaisesRegex(ValueError, "talos-pi.yaml"),
            ):
                self.write(
                    "transit/talos-pi",
                    provision,
                    recovery={"method": recovery, "requiredVersions": [1]},
                    usedBy=[KMS_REGISTRY],
                )
                inventory.load_inventory(self.root)

    def test_transit_requires_a_nonempty_list_of_unique_positive_versions(self) -> None:
        self.add_kms("pi")
        self.write("transit/talos-pi", TRANSIT, usedBy=[KMS_REGISTRY])
        with self.assertRaisesRegex(ValueError, "recovery.*requiredVersions"):
            inventory.load_inventory(self.root)
        for versions in (1, [], [True], [1.0], ["1"], [0], [-1], [1, 2, 1]):
            with self.subTest(versions=versions):
                self.write(
                    "transit/talos-pi",
                    TRANSIT,
                    recovery={"method": "snapshot", "requiredVersions": versions},
                    usedBy=[KMS_REGISTRY],
                )
                with self.assertRaisesRegex(ValueError, "recovery.requiredVersions"):
                    inventory.load_inventory(self.root)

    def test_kms_registration_links_cannot_be_swapped_between_clusters(self) -> None:
        path = self.add_kms("pi", "metal")
        inventory.load_inventory(self.root)
        document = json.loads(path.read_text())
        clusters = document["clusters"]
        clusters["pi"], clusters["metal"] = clusters["metal"], clusters["pi"]
        path.write_text(json.dumps(document))
        with self.assertRaisesRegex(ValueError, "clusters.pi.*talos-pi.yaml"):
            inventory.load_inventory(self.root)

    def test_every_kms_registration_needs_its_own_declaration(self) -> None:
        path = self.add_kms("pi")
        target = "secrets/openbao/transit/talos-pi.yaml"
        documents: list[dict[str, object]] = [
            {"clusters": []},
            {"clusters": {"pi": None}},
            {"clusters": {"pi": {"nodes": {"declaredIn": target}}}},
            {"clusters": {"pi": {"declaredIn": target}, "metal": {}}},
            {"clusters": {"Pi": {"declaredIn": target}}},
            {"clusters": {}, "declaredIn": target},
        ]
        for document in documents:
            with self.subTest(document=document):
                path.write_text(json.dumps(document))
                with self.assertRaisesRegex(ValueError, "talos-kms.json"):
                    inventory.load_inventory(self.root)

    def test_talos_key_requires_a_registration_even_if_both_links_are_absent(
        self,
    ) -> None:
        self.write(
            "transit/talos-pi",
            TRANSIT,
            recovery={"method": "snapshot", "requiredVersions": [1]},
        )
        with self.consumer.open("a") as out:
            out.write(marker("transit/talos-pi"))
        with self.assertRaisesRegex(ValueError, "talos-kms.json.*usedBy"):
            inventory.load_inventory(self.root)

    def test_noncanonical_declaration_paths(self) -> None:
        for key in (
            "kv/pi/zot/key",
            "workload-kv/data/pi/zot",
            "workload-kv/pi/*",
            "workload-kv/pi/+/token",
            'workload-kv/pi/bad"key',
            "workload-kv/pi/token*",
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
        self.add_verifier()
        self.write(PASSWORD, CERTIFICATE, "reissue")
        with self.assertRaisesRegex(ValueError, "generated password"):
            inventory.load_inventory(self.root)
        for encoding, limit in (("hex", 36), ("base64url", 54)):
            self.add_verifier(GENERATE | {"format": encoding, "bytes": limit})
            inventory.load_inventory(self.root)
            self.add_verifier(GENERATE | {"format": encoding, "bytes": limit + 1})
            with self.assertRaisesRegex(ValueError, "72-byte"):
                inventory.load_inventory(self.root)

    def test_reject_conflicting_wrapped_ownership_across_generations(self) -> None:
        self.add_kms("pi")
        for identity in ("pi/zot/password", PASSWORD, "pi/transit/talos-pi"):
            self.records(self.record | {"key_id": f"homelab/v1/{identity}/r2"})
            with (
                self.subTest(identity=identity),
                self.assertRaisesRegex(
                    ValueError, "manifest.json.*secrets/openbao/.*yaml"
                ),
            ):
                inventory.load_inventory(self.root)

    def test_reject_a_wrapped_identifier_used_verbatim_as_a_kv_path(self) -> None:
        self.write(f"workload-kv/{self.record['key_id']}", GENERATE)
        with self.assertRaisesRegex(ValueError, "manifest.json.*conflicts"):
            inventory.load_inventory(self.root)

    def test_require_the_source_link_even_if_missing_on_both_sides(self) -> None:
        self.write(VERIFIER, DERIVE, "rederive")
        self.consumer.write_text(marker(PASSWORD) + marker(VERIFIER))
        with self.assertRaisesRegex(ValueError, "htpasswd.yaml.*password.yaml.*usedBy"):
            inventory.load_inventory(self.root)

    def test_require_a_link_back_to_each_declaration(self) -> None:
        self.consumer.write_text(f"# Unrelated: secrets/openbao/{PASSWORD}.yaml\n")
        with self.assertRaisesRegex(ValueError, "consumer.py.*missing.*password.yaml"):
            inventory.load_inventory(self.root)
        self.consumer.write_text(marker("transit/missing"))
        with self.assertRaisesRegex(
            ValueError, "consumer.py.*no such.*transit/missing.yaml"
        ):
            inventory.load_inventory(self.root)
        self.consumer.write_text(marker(PASSWORD) + marker(PASSWORD))
        inventory.load_inventory(self.root)

    def test_discover_unlisted_consumers_independently_of_used_by(self) -> None:
        for name in (
            "clusters/new/tofu-workload/app.tf",
            "clusters/new/helm/templates/secret.yaml",
            "scripts/other.sh",
            "support/tools/config.json",
        ):
            with self.subTest(name=name):
                path = self.root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(
                    json.dumps(
                        {"items": [{"declaredIn": f"secrets/openbao/{PASSWORD}.yaml"}]}
                    )
                    if name.endswith(".json")
                    else "  " + marker(PASSWORD)
                )
                with self.assertRaisesRegex(
                    ValueError, "password.yaml.*usedBy"
                ) as error:
                    inventory.load_inventory(self.root)
                self.assertIn(name, str(error.exception))
                path.unlink()

    def test_malformed_markers_report_the_file_without_printing_values(self) -> None:
        for name, content in (
            ("bad.yaml", "# OpenBao declaration: sensitive-fixture"),
            ("bad.json", '{"declaredIn":"sensitive-fixture"}'),
            ("bad.json", '{"declaredIn":null}'),
            ("bad.json", '{"declaredIn":"a","declaredIn":"b"}'),
        ):
            with self.subTest(content=content):
                path = self.consumer.with_name(name)
                path.write_text(content)
                with self.assertRaisesRegex(ValueError, name) as error:
                    inventory.load_inventory(self.root)
                self.assertNotIn("sensitive-fixture", str(error.exception))
                path.unlink()

    def test_check_json_links_and_grants_together(self) -> None:
        name = "clusters/pi/openbao/consumers.json"
        path = self.root / name
        path.parent.mkdir(parents=True)
        self.write(PASSWORD, GENERATE, usedBy=[CONSUMER, name])
        grant = {
            "path": "pi/zot/password",
            "declaredIn": f"secrets/openbao/{PASSWORD}.yaml",
        }
        entry = {"namespace": "zot", "name": "zot", "read": [grant]}
        path.write_text(json.dumps({"consumers": [entry]}))
        inventory.load_inventory(self.root)
        grant["path"] = "pi/zot/other"
        path.write_text(json.dumps({"consumers": [entry]}))
        with self.assertRaisesRegex(
            ValueError, "consumers.json.*declaredIn.*other.yaml"
        ):
            inventory.load_inventory(self.root)
        path.write_text('{"consumers":[]}')
        with self.assertRaisesRegex(
            ValueError, "consumers.json.*missing declaredIn.*password.yaml"
        ):
            inventory.load_inventory(self.root)

    def test_exclude_archives_private_and_generated_files(self) -> None:
        for name in (
            ".worklog/done/archive.py",
            ".archive/2026-12-20/docs/experiments/trust/example.sh",
            "secrets/wrapped/record.json",
            "clusters/pi/talos/rendered/node.yaml",
            "clusters/pi/tofu/.terraform/provider.json",
            "clusters/pi/tofu/readers.generated.json",
        ):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(marker("transit/nonexistent"))
        inventory.load_inventory(self.root)
