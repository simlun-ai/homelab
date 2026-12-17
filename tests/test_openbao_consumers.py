"""Check the real Garage grant and reject ambiguous or overly broad input."""

import json
import tempfile
import unittest
from pathlib import Path

from homelab.openbao_consumers import load_consumers

CLUSTERS = Path(__file__).resolve().parents[1] / "clusters"


def grant(path: str) -> dict[str, str]:
    return {"path": path, "declaredIn": f"secrets/openbao/workload-kv/{path}.yaml"}


class ConsumerTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cluster = Path(temp.name) / "pi"
        self.path = self.cluster / "openbao/consumers.json"
        self.path.parent.mkdir(parents=True)
        self.entry: dict[str, object] = {
            "namespace": "example",
            "name": "example-tls",
            "read": [grant("pi/example/tls")],
        }

    def test_backup_garage_reader(self) -> None:
        reader = load_consumers(CLUSTERS / "backup")["garage-tls"]
        self.assertEqual(reader.read, ("backup/garage/tls",))
        self.assertEqual(reader.name, "garage-tls")
        self.assertEqual(reader.mount, "backup-eso")
        self.assertEqual(reader.service_account, "garage-tls-reader")
        self.assertEqual(
            reader.subject, "system:serviceaccount:garage:garage-tls-reader"
        )
        self.assertEqual(reader.policy, "backup-eso-garage-tls")
        self.assertEqual(reader.audience, "backup-eso-garage-tls")

    def test_independent_readers_in_one_namespace(self) -> None:
        server = self.entry | {
            "name": "server",
            "read": [grant("pi/example/api"), grant("pi/example/rpc")],
        }
        self.path.write_text(json.dumps({"consumers": [self.entry, server]}))
        readers = load_consumers(self.cluster)
        self.assertEqual(readers["server"].read, ("pi/example/api", "pi/example/rpc"))
        self.assertEqual(readers["example-tls"].read, ("pi/example/tls",))
        self.assertEqual(readers["server"].policy, "pi-eso-server")

    def test_only_literal_paths_in_the_cluster(self) -> None:
        for path in (
            "backup/example/tls",
            "pi",
            "pi/",
            "pi//tls",
            "pi/../trust",
            "pi/./tls",
            "pi/*",
            "pi/+/tls",
            "pi/%2e%2e",
            "pi/a\nb",
            'pi/a"b',
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.path.write_text(
                    json.dumps({"consumers": [self.entry | {"read": [grant(path)]}]})
                )
                load_consumers(self.cluster)

    def test_require_the_matching_declaration_for_every_grant(self) -> None:
        valid = grant("pi/example/tls")
        for invalid in (
            "pi/example/tls",
            {"path": valid["path"]},
            {"declaredIn": valid["declaredIn"]},
            valid | {"path": None},
            valid | {"declaredIn": None},
            valid | {"extra": True},
            valid | {"declaredIn": "secrets/openbao/workload-kv/pi/example/other.yaml"},
            valid | {"declaredIn": "secrets/openbao/transit/talos-pi.yaml"},
        ):
            reads = [grant("pi/example/other"), invalid]
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.path.write_text(
                    json.dumps({"consumers": [self.entry | {"read": reads}]})
                )
                load_consumers(self.cluster)

    def test_reject_invalid_entries(self) -> None:
        for change in (
            {"write": ["pi/example/tls"]},
            {"token": "unexpected"},
            {"namespace": "a/b"},
            {"name": "X"},
            {"name": "a" * 57},
            {"read": list[str]()},
            {"read": "pi/key"},
            {"read": [grant("pi/a"), grant("pi/a")]},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.path.write_text(json.dumps({"consumers": [self.entry | change]}))
                load_consumers(self.cluster)

    def test_duplicate_names_and_fields(self) -> None:
        entries = [self.entry, self.entry | {"namespace": "other"}]
        for source in (
            json.dumps({"consumers": entries}),
            '{"consumers": [], "consumers": []}',
        ):
            with self.assertRaises(ValueError):
                self.path.write_text(source)
                load_consumers(self.cluster)

    def test_explicit_empty_inventory(self) -> None:
        self.path.write_text('{"consumers":[]}')
        self.assertEqual(load_consumers(self.cluster), {})
