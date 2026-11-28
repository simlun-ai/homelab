"""Expose the Trust authority and credential helpers used by recovery operations."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trust_talos_credentials as credentials
from homelab.talos.authority import field as field
from homelab.talos.authority import talos_ca as talos_ca

config = credentials.config
secrets = config.secrets
