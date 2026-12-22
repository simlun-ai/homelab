"""Verify signed single-part and multipart transfers through Backup's S3 ingress."""

import argparse
import hashlib
import io
import json
import secrets
import subprocess
import sys
from contextlib import ExitStack, closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3  # pyright: ignore[reportMissingTypeStubs]
from boto3.s3.transfer import TransferConfig  # pyright: ignore[reportMissingTypeStubs]
from botocore.config import Config  # pyright: ignore[reportMissingTypeStubs]

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup_identity as backup
import cluster_clients
from homelab.talos import bootstrap, config

ENDPOINT = "https://s3.k8s-aux.simlun.se"
MIB = 1024 * 1024


def s3_client(response: bytes) -> Any:
    key = json.loads(response)
    if not key["accessKeyId"] or not key["secretAccessKey"]:
        raise ValueError("Missing temporary credentials")
    # boto3 generates its service clients at runtime.
    return boto3.client(  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        "s3",
        endpoint_url=ENDPOINT,
        region_name="garage",
        aws_access_key_id=key["accessKeyId"],
        aws_secret_access_key=key["secretAccessKey"],
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            response_checksum_validation="when_supported",
        ),
    )


def verify(label: str, original: bytes, downloaded: bytes) -> None:
    digest = hashlib.sha256(original).hexdigest()
    if (
        len(downloaded) != len(original)
        or hashlib.sha256(downloaded).hexdigest() != digest
    ):
        raise ValueError("Download differs from upload")
    print(f"PASS {label} ({len(downloaded)} bytes, SHA-256 {digest})", flush=True)


def check(kubectl: str, fd: int) -> bool:
    def garage(*args: str) -> bytes:
        return subprocess.check_output(
            [
                kubectl,
                "--kubeconfig",
                f"/proc/self/fd/{fd}",
                "-n",
                "garage",
                "exec",
                "garage-0",
                "--",
                "/garage",
                *args,
            ],
            pass_fds=(fd,),
            stderr=subprocess.PIPE,
            timeout=30,
        )

    bucket = "garage-check-" + secrets.token_hex(10)
    print(f"Temporary bucket and key name: {bucket}", flush=True)
    stage = "bucket creation"
    try:
        # Unwind in reverse order so object deletion still has a working key.
        with ExitStack() as cleanup:
            garage("bucket", "create", bucket)
            cleanup.callback(garage, "bucket", "delete", "--yes", bucket)

            stage = "key creation"
            expiry = datetime.now(UTC) + timedelta(hours=1)
            payload = json.dumps({"name": bucket, "expiration": expiry.isoformat()})
            response = garage("json-api", "CreateKey", payload)
            cleanup.callback(garage, "key", "delete", "--yes", bucket)
            s3 = cleanup.enter_context(closing(s3_client(response)))
            stage = "bucket grant"
            garage("bucket", "allow", bucket, "--key", bucket, "--read", "--write")

            transfer = TransferConfig(
                multipart_threshold=8 * MIB, multipart_chunksize=8 * MIB
            )
            for size in (1, 17):
                path = f"nested/check + å {size}.bin"
                data = secrets.token_bytes(size * MIB)
                stage = f"{size} MiB upload"
                cleanup.callback(s3.delete_object, Bucket=bucket, Key=path)
                s3.upload_fileobj(io.BytesIO(data), bucket, path, Config=transfer)
                stage = f"{size} MiB download"
                dest = io.BytesIO()
                s3.download_fileobj(bucket, path, dest, Config=transfer)
                verify(stage, data, dest.getvalue())

                # This single GET failed CRC32 validation on v2.4.1.
                if size == 17:
                    stage = "multipart single GET"
                    result = s3.get_object(
                        Bucket=bucket, Key=path, ChecksumMode="ENABLED"
                    )
                    with closing(result["Body"]) as body:
                        verify(stage, data, body.read())
            stage = "cleanup"
    except (Exception, KeyboardInterrupt) as exc:
        # Neither the key response nor SDK and kubectl diagnostics are safe to log.
        print(
            f"FAIL at {stage} ({type(exc).__name__}). "
            f"Check for leftover resources named {bucket}.",
            file=sys.stderr,
        )
        return False
    print("PASS cleanup")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ram-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        bootstrap.harden()
        kubectl = bootstrap.executable(backup.SCOPE / "bin/kubectl", "kubectl")
        with config.memory_file(
            cluster_clients.get_kubeconfig("backup", args.ram_root)
        ) as fd:
            return 0 if check(kubectl, fd) else 1
    except bootstrap.PreflightError as exc:
        print(f"Garage system test preflight failed: {exc}", file=sys.stderr)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        print("Backup client setup failed.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
