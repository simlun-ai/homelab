"""Verify live ZFS report formatting with disposable command responses."""

import io
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import zfs_status
import zfs_status_host as report

RAW_STATUS = "  pool: tank\n state: ONLINE\n  scan: scrub repaired 0B\nerrors: No known data errors\n"
RAW_CAPACITY = "tank\tONLINE\t1073741824\t536870912\t536870912\t50\t4\n"
RAW_DATASETS = (
    "tank\tfilesystem\t536870912\t536870912\t1024\t2048\tavailable\tno\tnone\n"
    "tank/vol\tvolume\t8192\t536870912\t4096\t1024\tavailable\t-\t-\n"
)
RAW_SNAPSHOTS = (
    "tank/vol@latest\t172800\t1024\t4096\ntank/vol@previous\t86400\t1024\t4096\n"
)


def result(
    stdout: str = "", *, code: int = 0, stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout, stderr)


class ZFSStatusTests(unittest.TestCase):
    def test_report_shows_raw_output_first_and_summarizes_snapshots(self) -> None:
        output = io.StringIO()
        with (
            patch.object(
                report.subprocess,
                "run",
                side_effect=[
                    result(text)
                    for text in (RAW_STATUS, RAW_CAPACITY, RAW_DATASETS, RAW_SNAPSHOTS)
                ],
            ) as query,
            redirect_stdout(output),
        ):
            self.assertEqual(report.main("backup"), 0)
        raw, summary = output.getvalue().split("ZFS summary for Backup")
        self.assertIn("$ zpool status -P", raw)
        self.assertIn(RAW_CAPACITY, raw)
        self.assertIn(RAW_DATASETS, raw)
        self.assertIn(RAW_SNAPSHOTS, raw)
        self.assertIn("1.0 GiB", summary)
        self.assertIn("50%", summary)
        self.assertIn("scrub repaired 0B", summary)
        self.assertIn("Total snapshots  2", summary)
        self.assertIn("1970-01-03 00:00", summary)
        self.assertIn("latest", summary)
        self.assertNotIn("previous", summary)
        self.assertEqual(
            [call.args[0][2:] for call in query.call_args_list],
            [[f"/usr/local/sbin/{tool}", *args] for tool, *args in report.COMMANDS],
        )

    def test_no_imported_pools_or_snapshots_is_a_complete_report(self) -> None:
        output = io.StringIO()
        with (
            patch.object(
                report.subprocess,
                "run",
                side_effect=[
                    result(stderr="no pools available\n"),
                    result(code=1, stderr="no pools available\n"),
                    result(),
                    result(),
                ],
            ),
            redirect_stdout(output),
        ):
            self.assertEqual(report.main("trust"), 0)
        self.assertIn("No imported pools.", output.getvalue())
        self.assertIn("No snapshots.", output.getvalue())

    def test_failed_snapshot_query_is_distinguished_from_an_empty_list(self) -> None:
        output = io.StringIO()
        with (
            patch.object(
                report.subprocess,
                "run",
                side_effect=[
                    result(RAW_STATUS),
                    result(RAW_CAPACITY),
                    result(RAW_DATASETS),
                    result(code=1, stderr="permission denied\n"),
                ],
            ),
            redirect_stdout(output),
        ):
            self.assertEqual(report.main("trust"), 1)
        self.assertIn("permission denied", output.getvalue())
        self.assertIn("Snapshot report unavailable.", output.getvalue())
        self.assertIn("Report incomplete.", output.getvalue())
        self.assertNotIn(report.COMPLETE, output.getvalue())

    def test_both_cluster_profiles_run_the_same_report_with_their_scoped_image(
        self,
    ) -> None:
        for name in ("trust", "backup"):
            scope = zfs_status.ROOT / "clusters" / name
            (node,) = zfs_status.profile(scope)
            session = zfs_status.Talos(["talosctl", "--nodes", node.address], 7)
            output = io.StringIO()
            with (
                self.subTest(scope=name),
                patch.object(
                    zfs_status.maintenance,
                    "debug_python",
                    return_value=f"raw and summary\n{report.COMPLETE}\n".encode(),
                ) as debug,
                redirect_stdout(output),
            ):
                self.assertEqual(zfs_status.show_report(session, scope), 0)
                self.assertEqual(output.getvalue(), "raw and summary\n")
            debug.assert_called_once_with(
                session.command,
                7,
                zfs_status.maintenance.python_image(scope),
                Path(report.__file__),
                name,
                namespace="cri",
            )
