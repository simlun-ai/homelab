"""Public Backup identity shared by installation and routine clients."""

from pathlib import Path

from homelab.talos import reconcile

ROOT = Path(__file__).resolve().parents[1]
SCOPE = ROOT / "clusters/backup"
RECORD = ROOT / "secrets/wrapped/backup-talos-bootstrap.json"
KEY_ID = "homelab/v1/backup/talos/bootstrap/r1"
NODE = "10.10.0.15"
# Verified in Talos maintenance mode and used for the KMS registration.
NODE_UUID = "038e1b94-a0f6-11e4-9c0a-9d5496c01100"
ENDPOINT = f"https://{NODE}:6443"


def verify_backup_node(command: list[str], fd: int) -> None:
    reconcile.verify_node(command, fd, "Backup", NODE_UUID)
