"""Cache reviewed public Helm inputs by SHA-256 digest."""

import hashlib
import os
import re
import stat
import tempfile
import urllib.request
from pathlib import Path

MAX_CHART_BYTES = 4 * 1024 * 1024


def verified_download(
    directory: Path,
    source: str | urllib.request.Request,
    checksum: str,
    limit: int,
    *,
    size: int | None = None,
    label: str = "Helm chart",
) -> tuple[Path, bytes]:
    """Return the cache path for linking and the verified bytes for parsing."""
    url = source if isinstance(source, str) else source.full_url
    if not url.startswith("https://") or not re.fullmatch(r"[0-9a-f]{64}", checksum):
        raise ValueError(f"Invalid {label} pin")
    entry = directory / checksum

    def valid(data: bytes) -> bool:
        return (
            len(data) <= limit
            and (size is None or len(data) == size)
            and hashlib.sha256(data).hexdigest() == checksum
        )

    try:
        fd = os.open(entry, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        pass
    else:
        with os.fdopen(fd, "rb") as cached:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError(f"Expected regular cache file: {entry}")
            data = cached.read(limit + 1)
        if valid(data):
            return entry, data

    with urllib.request.urlopen(source, timeout=30) as response:
        data = response.read(limit + 1)
    if not valid(data):
        raise ValueError(f"{label} digest or size mismatch")
    with tempfile.TemporaryDirectory(dir=directory) as staging:
        temporary = Path(staging) / "download"
        temporary.write_bytes(data)
        temporary.replace(entry)
    return entry, data
