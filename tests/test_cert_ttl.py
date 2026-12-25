"""Offline TLS lifetime reports using public fixtures and simulated endpoints."""

import base64
import io
import json
import subprocess
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, call, patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes

import cert_ttl as ttl
from test_talos_session import kubeconfig, talosconfig
from test_trust_talos_credentials import fixtures

NOW = datetime(2026, 12, 25, tzinfo=UTC)
END = NOW + timedelta(days=90)
PEM = fixtures(90 * 24, now=NOW)[1]
LEAF = x509.load_pem_x509_certificate(PEM)
OTHER = x509.load_pem_x509_certificate(fixtures(90 * 24, "other", now=NOW)[1])


def certificate(name: str, **status: object) -> dict[str, object]:
    ns, resource = name.split("/")
    return {
        "metadata": {"namespace": ns, "name": resource},
        "spec": {"secretName": resource + "-tls", "dnsNames": ["ignored.invalid"]},
        "status": status,
    }


def inventory(*items: dict[str, object]) -> bytes:
    return json.dumps({"items": items}).encode()


class LifetimeReport(unittest.TestCase):
    def setUp(self) -> None:
        self.probe = self.enterContext(patch.object(ttl, "served", return_value=LEAF))
        self.ssh = self.enterContext(patch.object(ttl.operator, "exchange"))
        self.ssh.return_value = json.dumps(
            {
                "saved_cert_not_before": NOW.isoformat(),
                "saved_cert_not_after": END.isoformat(),
                "saved_fingerprint": LEAF.fingerprint(hashes.SHA256()).hex(),
            }
        ).encode()

    def test_estimates_and_signed_days_in_expiry_order(self) -> None:
        long = ttl.certbot_row("long", NOW, END)
        short = ttl.certbot_row("short", NOW, NOW + timedelta(days=6))
        self.assertEqual(long.renewal, NOW + timedelta(days=60))
        self.assertEqual(short.renewal, NOW + timedelta(days=3))
        self.assertEqual(
            ttl.certbot_row("boundary", NOW, NOW + timedelta(days=10)).renewal,
            NOW + timedelta(days=10) * 2 / 3,
        )
        lines = ttl.render(
            [long, ttl.Row("pending", None), short], NOW + timedelta(days=4)
        ).splitlines()
        self.assertEqual(
            lines[0].split(),
            "Certificate NotBefore UTC Expires UTC TTL Renewal UTC Renew in Source / status".split(),
        )
        self.assertEqual(
            lines[1].split()[:6],
            ["short", "2026-12-25", "2026-12-31", "2d", "2026-12-28", "-1d"],
        )
        self.assertEqual(
            lines[2].split()[:6],
            ["long", "2026-12-25", "2027-03-25", "86d", "2027-02-23", "56d"],
        )
        self.assertEqual(
            lines[3].split(), ["pending", "-", "Unknown", "-", "-", "-", "Unknown"]
        )

    def test_countdown_units_for_both_sides_of_each_boundary(self) -> None:
        for seconds, expected in (
            (86400, "1d"),
            (86399, "23h"),
            (3600, "1h"),
            (3599, "59m"),
            (60, "1m"),
            (59, "<1m"),
        ):
            with self.subTest(seconds=seconds):
                delta = timedelta(seconds=seconds)
                self.assertEqual(ttl.countdown(NOW + delta, NOW), expected)
                self.assertEqual(ttl.countdown(NOW - delta, NOW), "-" + expected)
        self.assertEqual(ttl.countdown(NOW, NOW), "now")
        self.assertEqual(ttl.countdown(None, NOW), "-")
        row = ttl.Row("short", NOW + timedelta(hours=14), NOW - timedelta(minutes=5))
        self.assertEqual(
            ttl.render([row], NOW).splitlines()[1].split()[3:6],
            ["14h", "2026-12-24", "-5m"],
        )

    def test_ups_reads_only_public_status_and_compares_fingerprints(self) -> None:
        self.assertEqual(
            ttl.coordinator_rows(), [ttl.certbot_row("KMS saved + served", NOW, END)]
        )
        self.ssh.assert_called_once_with(
            ["/usr/local/sbin/trust-kms-acme-record", "status", "production"],
            b"",
            limit=4096,
        )
        self.probe.assert_called_once_with("kms.k8s-aux.simlun.se")
        self.probe.return_value = OTHER
        saved, served = ttl.coordinator_rows()
        self.assertEqual(saved.expiry, served.expiry)
        self.assertEqual(saved.not_before, NOW)
        self.assertEqual(served.not_before, OTHER.not_valid_before_utc)
        self.assertTrue(served.problem)
        self.assertIsNone(served.renewal)
        self.assertIn("MISMATCH", served.source)

    def test_ups_legacy_record_and_unavailable_listener(self) -> None:
        self.ssh.return_value = b'{"saved_cert_not_before":null,"saved_cert_not_after":null,"saved_fingerprint":null}'
        self.assertEqual(
            ttl.coordinator_rows(), [ttl.certbot_row("KMS served", NOW, END)]
        )
        self.ssh.side_effect = OSError("private")
        self.probe.side_effect = TimeoutError("private")
        rows = ttl.coordinator_rows()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row.problem for row in rows))
        self.assertNotIn("private", ttl.render(rows, NOW))

    def test_discovery_includes_new_namespaces_and_uses_actual_schedule(self) -> None:
        items = inventory(
            certificate(
                "new/dynamic",
                notBefore="2026-12-24T20:00:00-04:00",
                notAfter=END.isoformat(),
                renewalTime="2027-01-21T01:00:00+01:00",
            ),
            certificate("two/pending"),
            certificate("three/unscheduled", notAfter=END.isoformat()),
            certificate(
                "four/failed",
                notAfter=END.isoformat(),
                conditions=[{"type": "Ready", "status": "False"}],
            ),
        )
        get = Mock(return_value=items)
        with patch.dict(ttl.TRUST_HOSTS, {}, clear=True):
            dynamic, pending, unscheduled, failed = ttl.cluster_rows("trust", get)
        get.assert_called_once_with(
            "certificates.cert-manager.io", "--all-namespaces", "-o", "json"
        )
        self.assertEqual(dynamic.renewal, NOW + timedelta(days=27))
        self.assertEqual(dynamic.not_before, NOW)
        self.assertEqual(dynamic.expiry, END)
        self.assertTrue(pending.problem)
        self.assertEqual(unscheduled.source, "Unscheduled")
        self.assertIsNone(unscheduled.not_before)
        self.assertIsNone(unscheduled.renewal)
        self.assertTrue(failed.problem)
        self.probe.assert_not_called()

    def test_trust_reads_only_named_public_leaves_and_checks_known_hosts(self) -> None:
        data = inventory(
            *(certificate(name, notAfter=END.isoformat()) for name in ttl.TRUST_HOSTS)
        )
        get = Mock(side_effect=[data, *[base64.b64encode(PEM)] * len(ttl.TRUST_HOSTS)])
        rows = ttl.cluster_rows("trust", get)
        self.assertEqual(len(rows), len(ttl.TRUST_HOSTS))
        self.assertFalse(any(row.problem for row in rows))
        self.assertTrue(all(row.not_before == NOW for row in rows))
        for query in get.call_args_list[1:]:
            self.assertEqual(query.args[2], "secret")
            self.assertEqual(query.args[-1], r"jsonpath={.data.tls\.crt}")
        self.assertEqual(
            self.probe.call_args_list, [call(host) for host in ttl.TRUST_HOSTS.values()]
        )

    def test_stale_start_uses_saved_validity_without_stale_renewal(self) -> None:
        item = certificate(
            "headlamp/headlamp",
            notBefore=(NOW - timedelta(days=1)).isoformat(),
            notAfter=END.isoformat(),
            renewalTime=(END - timedelta(days=30)).isoformat(),
        )
        get = Mock(return_value=base64.b64encode(PEM))
        (row,) = ttl.endpoint_rows(
            get, ttl.managed_row(item), "headlamp-tls", ("headlamp.example",)
        )
        self.assertEqual(row.not_before, NOW)
        self.assertTrue(row.problem)
        self.assertIsNone(row.renewal)

    def test_backup_copies_and_both_garage_hosts_without_trust_access(self) -> None:
        get = Mock(
            side_effect=[
                inventory(
                    certificate("kube-system/metrics-server", notAfter=END.isoformat())
                ),
                base64.b64encode(PEM),
                base64.b64encode(PEM),
            ]
        )

        def probe(host: str) -> x509.Certificate:
            return OTHER if host.startswith("s3.") else LEAF

        self.probe.side_effect = probe
        rows = {r.name: r for r in ttl.cluster_rows("backup", get)}
        self.assertIn("kube-system/metrics-server", rows)
        self.assertEqual(rows["garage/garage-tls"].expiry, END)
        self.assertEqual(rows["garage/garage-tls"].not_before, NOW)
        self.assertEqual(
            rows["s3.k8s-aux.simlun.se"].not_before, OTHER.not_valid_before_utc
        )
        self.assertEqual(
            rows["headlamp/headlamp-tls"].source, "See Trust/cert-backup-headlamp"
        )
        self.assertIsNone(rows["garage/garage-tls"].renewal)
        self.assertTrue(rows["s3.k8s-aux.simlun.se"].problem)
        self.assertEqual(self.probe.call_count, 3)
        self.ssh.assert_not_called()

    def test_partial_failure_keeps_remaining_dates_and_suppresses_errors(self) -> None:
        get = Mock(
            side_effect=[
                inventory(
                    certificate("bad/date", notAfter="sensitive"),
                    certificate("good/date", notAfter=END.isoformat()),
                ),
                RuntimeError("sensitive"),
                base64.b64encode(PEM),
            ]
        )
        rows = ttl.cluster_rows("backup", get)
        output = ttl.render(rows, NOW)
        self.assertIn("good/date", output)
        self.assertIn("Served only", output)
        self.assertNotIn("sensitive", output)
        self.assertTrue(any(row.problem for row in rows))

    def test_scoped_clients_and_api_roots(self) -> None:
        active = ttl.session.Session(talosconfig("trust"), kubeconfig("trust"), END)
        with (
            patch.object(ttl.session, "resolve", return_value=active),
            patch.object(ttl.clients, "get_talos_client") as issue,
            patch.object(
                ttl.bootstrap, "capture_bundle", return_value=inventory()
            ) as capture,
            patch.dict(ttl.TRUST_HOSTS, {}, clear=True),
        ):
            rows = ttl.cluster_report("trust", Path("/dev/shm"))
        issue.assert_not_called()
        self.assertEqual(
            capture.call_args.args[0][0],
            str(ttl.clients.CLUSTERS / "trust/bin/kubectl"),
        )
        self.assertIn("--cache-dir", capture.call_args.args[0])
        self.assertTrue(all(row.not_before for row in rows if row.expiry))
        self.assertEqual(
            {row.name for row in rows if row.expiry},
            {"Talos API", "Talos API CA", "Kubernetes API", "Kubernetes API CA"},
        )
        self.assertEqual(
            [probe.args[1] for probe in self.probe.call_args_list], [50000, 6443]
        )
        self.assertTrue(
            all(
                probe.args[2].startswith(b"-----BEGIN CERTIFICATE")
                for probe in self.probe.call_args_list
            )
        )

    def test_exit_status_for_expired_or_incomplete_rows(self) -> None:
        for row, expected in (
            (ttl.Row("active", datetime.now(UTC) + timedelta(days=10)), 0),
            (ttl.Row("expired", datetime.now(UTC) - timedelta(seconds=1)), 1),
            (ttl.Row("missing", None, problem=True), 1),
        ):
            with (
                patch.object(sys, "argv", ["cert_ttl.py", "ups-aux"]),
                patch.object(ttl.os, "umask"),
                patch.object(ttl, "coordinator_rows", return_value=[row]),
                patch.object(sys, "stdout", io.StringIO()),
            ):
                self.assertEqual(ttl.main(), expected)

    def test_make_targets_select_only_the_requested_scope(self) -> None:
        for scope in (
            "trust",
            "backup",
            "pi",
            "metal",
            "ups-aux",
            "ups-pi",
            "ups-metal",
            "invalid",
        ):
            ups = scope.startswith("ups-") or scope == "invalid"
            directory = "support/ups" if ups else f"clusters/{scope}"
            result = subprocess.run(
                ["make", "-sn", "-C", directory, "cert-ttl", f"HOST={scope}"],
                cwd=ttl.clients.ROOT,
                check=True,
                capture_output=True,
                text=True,
            )
            if scope in {"trust", "backup", "ups-aux"}:
                self.assertIn("cert_ttl.py", result.stdout)
                self.assertIn(scope, result.stdout)
            else:
                self.assertNotIn("cert_ttl.py", result.stdout)
                self.assertIn("exit 2", result.stdout)
