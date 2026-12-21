"""Check the workstation entry points without installing packages or using hardware."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from check_python import check_pins

ROOT = Path(__file__).resolve().parents[1]


class WorkstationPython(unittest.TestCase):
    def test_workstation_tools_share_setup_and_keep_cluster_pins_separate(self) -> None:
        plan = subprocess.check_output(
            ["make", "-n", "workstation-tools"], cwd=ROOT, text=True
        )
        for step in (
            "/offline.py",
            "/scripts/check_python.py",
            "install --scope . --tool htpasswd",
            "/kms-rehearsal-requirements.txt",
            "/support/ups/requirements.txt",
            "/ansible-inventory",
        ):
            with self.subTest(step=step):
                self.assertEqual(plan.count(step), 1)
        self.assertLess(
            plan.index("/support/ups/requirements.txt"),
            plan.index("/ansible-inventory"),
        )
        self.assertIn("--syntax-check", plan)
        for cluster in ("trust", "backup"):
            scope = ROOT / "clusters" / cluster
            with self.subTest(cluster=cluster):
                self.assertEqual(plan.count(f'-C "{scope}" tools tofu-tools'), 1)
                for tools in ("admin-shell", "talosctl --tool kubectl", "tofu"):
                    command = f'install --tool {tools} --scope "{scope}"'
                    self.assertEqual(plan.count(command), 1)
        self.assertNotIn("secrets/wrapped", plan)

    def test_cluster_tool_checks_keep_their_scope_and_run_once(self) -> None:
        for cluster in ("trust", "backup"):
            scope = ROOT / "clusters" / cluster
            for extra in ((), ("check-kubectl", "check-talosctl")):
                with self.subTest(cluster=cluster, extra=extra):
                    plan = subprocess.check_output(
                        ["make", "-n", "-C", scope, "check-tools", *extra], text=True
                    )
                    expected = ["admin-shell", "talosctl"]
                    if cluster == "trust" or extra:
                        expected.append("kubectl")
                    self.assertNotIn(" install ", plan)
                    self.assertEqual(plan.count("check --tool "), len(expected))
                    for tool in expected:
                        check = f'check --tool {tool} --scope "{scope}"'
                        self.assertEqual(plan.count(check), 1)

    def test_boot_media_keeps_cluster_architecture_and_maintenance_iso(self) -> None:
        for cluster, arch, schematic in (
            ("trust", "arm64", "trust-cp1-early-network.schematic.yaml"),
            ("backup", "amd64", "backup-cp1.schematic.yaml"),
        ):
            with self.subTest(cluster=cluster):
                scope = ROOT / "clusters" / cluster
                # Print each argument separately without downloading or writing media.
                args = subprocess.check_output(
                    [
                        "make",
                        "-s",
                        "-j1",
                        "-C",
                        scope,
                        r"PYTHON=printf '%s\n'",
                        "BOOT_ARCH=wrong",
                        "ISO_SCHEMATIC=wrong",
                        "SCHEMATIC=custom path.yaml",
                        "DEVICE=/fixture disk",
                        "installer-image",
                        "iso",
                        "iso-write",
                    ],
                    text=True,
                ).splitlines()
                tool = ["-I", "-B", f"{scope}/../common/schematic.py"]
                target = ["--arch", arch, "--scope", str(scope), "--"]
                iso = str(scope / "talos" / schematic)
                register = tool + ["--", "custom path.yaml"]
                installer = tool + ["--installer-image", *target, "custom path.yaml"]
                download = tool + ["--iso", *target, iso]
                write = tool + ["--write-iso=/fixture disk", *target, iso]
                self.assertEqual(args, register + installer + download + write)

    def test_boot_media_rejects_missing_inputs_before_running_the_helper(self) -> None:
        for cluster in ("trust", "backup"):
            for goal, var in (
                ("installer-image", "SCHEMATIC"),
                ("iso-write", "DEVICE"),
            ):
                with self.subTest(cluster=cluster, goal=goal):
                    result = subprocess.run(
                        ["make", "-s", "PYTHON=echo", goal, f"{var}="],
                        cwd=ROOT / "clusters" / cluster,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertIn(f"Set {var} ", result.stderr)
                    self.assertEqual(result.stdout, "")

    def test_smoke_targets_run_one_scoped_process(self) -> None:
        for cluster, runner in (
            ("trust", "run_smoke_tests.py"),
            ("backup", "run_backup_smoke_tests.py"),
        ):
            for suite in ("all", "infrastructure", "workload"):
                target = "smoke-test" if suite == "all" else f"smoke-test-{suite}"
                with self.subTest(cluster=cluster, target=target):
                    plan = subprocess.check_output(
                        ["make", "-n", "-C", ROOT / "clusters" / cluster, target],
                        text=True,
                    )
                    self.assertIn("check --tool talosctl", plan)
                    self.assertIn("check --tool kubectl", plan)
                    self.assertEqual(plan.count("/smoke-tests/"), 1)
                    self.assertIn(f"/{cluster}/smoke-tests/{runner}", plan)
                    self.assertIn(f'--suite "{suite}"', plan)

    def test_installers_only_accept_listed_hashed_wheels(self) -> None:
        for scope, target in (
            (".", "python-tools"),
            ("support/hsm", "kms-rehearsal-tools"),
        ):
            with self.subTest(target=target):
                plan = subprocess.check_output(
                    ["make", "-n", "-C", scope, target], cwd=ROOT, text=True
                )
                (install,) = (
                    line
                    for line in plan.splitlines()
                    if " pip " in line and " install " in line
                )
                for flag in (
                    "--require-hashes",
                    "--no-deps",
                    "--only-binary=:all:",
                    "--force-reinstall",
                ):
                    self.assertIn(flag, install.split())

    def test_check_rejects_missing_or_outdated_pins(self) -> None:
        with TemporaryDirectory() as directory:
            pins = Path(directory) / "requirements.txt"
            for package, reason in (
                ("homelab-missing-fixture", "missing"),
                ("pip", "found"),
            ):
                with self.subTest(package=package):
                    pins.write_text(
                        f"# fixture\n\n{package}==0.0 --hash=sha256:{'0' * 64}\n"
                    )
                    with self.assertRaisesRegex(SystemExit, reason):
                        check_pins(pins)

    def test_check_requires_valid_hashes_on_every_pin(self) -> None:
        with TemporaryDirectory() as directory:
            pins = Path(directory) / "requirements.txt"
            for suffix in ("", " --hash=sha256:abcd", " --hash=md5:" + "0" * 32):
                with self.subTest(suffix=suffix):
                    pins.write_text(f"fixture==1.0{suffix}\n")
                    with self.assertRaisesRegex(SystemExit, "SHA-256"):
                        check_pins(pins)

    def test_rehearsal_install_rejects_shared_environment(self) -> None:
        with TemporaryDirectory() as directory:
            result = subprocess.run(
                [
                    "make",
                    "-C",
                    "support/hsm",
                    "kms-rehearsal-tools",
                    f"KMS_VENV={directory}",
                    f"HOMELAB_VENV={directory}",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("separate KMS_VENV", result.stderr)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_python_uses_selected_environment_and_stdin(self) -> None:
        result = subprocess.check_output(
            ["make", "-s", "python", f"HOMELAB_VENV={sys.prefix}"],
            cwd=ROOT,
            input="import sys, boto3, yaml, homelab_secrets.wrapping\n"
            "print(sys.prefix, sys.flags.isolated, sys.dont_write_bytecode)\n",
            text=True,
        )
        self.assertEqual(result.strip(), f"{sys.prefix} 1 True")

    def test_probes_use_the_kms_environment(self) -> None:
        for scope, target in (
            ("clusters/trust", "kms-probe-seal"),
            ("clusters/trust", "kms-probe-unseal"),
            ("support/ups", "kms-tls-check"),
        ):
            with self.subTest(target=target):
                result = subprocess.check_output(
                    [
                        "make",
                        "-n",
                        "-C",
                        scope,
                        target,
                        "KMS_VENV=/probe",
                        "HOMELAB_VENV=/admin",
                    ],
                    cwd=ROOT,
                    text=True,
                )
                self.assertIn('"/probe/bin/python"', result)
                self.assertNotIn("/admin/", result)
