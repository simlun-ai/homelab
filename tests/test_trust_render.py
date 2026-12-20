"""Regression checks for public bundle assembly; no Talos secrets are used."""

import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

SCRIPT = Path(__file__).resolve().parents[1] / "clusters/trust/render.py"
spec = importlib.util.spec_from_file_location("trust_render", SCRIPT)
assert spec is not None and spec.loader is not None
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class TrustRenderTests(unittest.TestCase):
    def test_rejects_crlf_without_normalizing_it(self) -> None:
        with TemporaryDirectory() as directory:
            patches = Path(directory)
            cluster = patches / "cluster"
            cluster.mkdir()
            (cluster / "hostname.yaml").write_bytes(
                b"apiVersion: v1alpha1\r\nkind: HostnameConfig\r\nhostname: test\r\n"
            )
            with patch.object(module, "PATCHES", patches):
                with self.assertRaisesRegex(ValueError, "LF-terminated"):
                    module.render()

    def test_rejects_duplicate_document_identity(self) -> None:
        with TemporaryDirectory() as directory:
            patches = Path(directory)
            cluster = patches / "cluster"
            cluster.mkdir()
            for name in ("first", "second"):
                (cluster / f"{name}.yaml").write_text(
                    "apiVersion: v1alpha1\nkind: HostnameConfig\nhostname: test\n"
                )
            with patch.object(module, "PATCHES", patches):
                with self.assertRaisesRegex(ValueError, "Duplicate Talos document"):
                    module.render()

    def test_eight_hour_admin_kubeconfigs_in_both_bundles(self) -> None:
        for cluster in ("trust", "backup"):
            path = (
                SCRIPT.parents[1] / cluster / "talos/rendered" / f"{cluster}-cp1.yaml"
            )
            base = [
                doc for doc in yaml.safe_load_all(path.read_bytes()) if "version" in doc
            ]
            self.assertEqual(
                base,
                [
                    {
                        "version": "v1alpha1",
                        "cluster": {"adminKubeconfig": {"certLifetime": "8h0m0s"}},
                    }
                ],
            )

    def test_base_patch_rejects_mixed_metadata_secrets_and_duplicates(self) -> None:
        base = "version: v1alpha1\ncluster:\n  adminKubeconfig:\n    certLifetime: 8h0m0s\n"
        with (
            TemporaryDirectory() as directory,
            patch.object(module, "PATCHES", Path(directory)),
        ):
            cluster = Path(directory) / "cluster"
            cluster.mkdir()
            path = cluster / "first.yaml"
            for extra in (
                "kind: HostnameConfig\n",
                "apiVersion: v1alpha1\n",
                "  token: dummy\n",
            ):
                path.write_text(base + extra)
                with self.assertRaises(ValueError):
                    module.render()
            path.write_text(base)
            (cluster / "second.yaml").write_text(base)
            with self.assertRaisesRegex(ValueError, "Duplicate Talos document"):
                module.render()

    def test_committed_bundle_matches_sources(self) -> None:
        self.assertEqual(module.RENDERED.read_bytes(), module.render())


if __name__ == "__main__":
    unittest.main()
