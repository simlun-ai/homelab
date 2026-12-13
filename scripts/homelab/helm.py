"""Download a reviewed public Helm chart archive."""

import hashlib
import re
import urllib.request

MAX_CHART_BYTES = 4 * 1024 * 1024


def download_chart(url: str, checksum: str) -> bytes:
    if not url.startswith("https://") or not re.fullmatch(r"[0-9a-f]{64}", checksum):
        raise ValueError("Invalid Helm chart pin")
    with urllib.request.urlopen(url, timeout=30) as response:
        archive = response.read(MAX_CHART_BYTES + 1)
    if (
        len(archive) > MAX_CHART_BYTES
        or hashlib.sha256(archive).hexdigest() != checksum
    ):
        raise ValueError(f"Helm chart checksum or size mismatch for {url}")
    return archive
