"""Select cluster credentials and stage the public inputs for each OpenTofu root."""

import json
import shutil
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import yaml

import backup_talos_install
import trust_certificates
import trust_clients
from homelab.openbao_consumers import load_consumers
from homelab.talos import bootstrap
from tofu_key import ROOT, StateScope

SHARED_PINS = ROOT / "clusters/common/helm/pins"
SHARED_CHARTS = ("zfs-localpv", "metallb", "external-secrets")


def check_cert_manager_record() -> None:
    record = trust_clients.CLOUDFLARE_RECORD
    bootstrap.require_private_repository(root=ROOT, record=record)
    if record.is_symlink() or not record.is_file():
        raise bootstrap.PreflightError("Enroll the Trust cert-manager DNS token first")


def cert_manager_environment() -> dict[str, str]:
    return {
        "TF_VAR_cert_manager_cloudflare_token": trust_clients.recover_cloudflare_token()
    }


@dataclass(frozen=True)
class RootProfile:
    charts: tuple[str, ...]
    local_charts: tuple[str, ...]
    load_kubeconfig: Callable[[Path], bytes]
    check_credentials: Callable[[], None] | None = None
    load_environment: Callable[[], dict[str, str]] | None = None
    stage_extra: Callable[[Path, Path, Path], None] | None = None


def stage_trust_workload(cluster: Path, config: Path, work: Path) -> None:
    (work / "certificate-publishers.generated.json").write_text(
        json.dumps(trust_certificates.publishers())
    )
    with (cluster / "toolchain.toml").open("rb") as source:
        pin = tomllib.load(source)["kubectl"]
    versions = yaml.safe_load((cluster / "versions.yaml").read_text())
    version = versions["kubectl"]["version"]
    url = pin["url"].format(version=version, arch="arm64")
    checksum = pin["sha256"]["arm64"]
    (work / "backup-kubectl.json").write_text(
        json.dumps({"url": url, "sha256": checksum})
    )
    shutil.copyfile(
        config / "openbao-jobs-tools.json", work / "openbao-jobs-tools.json"
    )
    shutil.copyfile(config / "talos-kms.json", work / "talos-kms.json")


def stage_openbao_readers(cluster: Path, _config: Path, work: Path) -> None:
    readers: dict[str, dict[str, dict[str, str]]] = {}
    for reader in load_consumers(cluster).values():
        readers.setdefault(reader.namespace, {})[reader.name] = {
            "serviceAccount": reader.service_account,
            "mount": reader.mount,
            "audience": reader.audience,
        }
    (work / "openbao-readers.generated.json").write_text(json.dumps(readers))
    shutil.copytree(
        ROOT / "clusters/common/helm/charts/openbao-readers", work / "openbao-readers"
    )


PROFILES = {
    StateScope("trust", "infrastructure"): RootProfile(
        ("zfs-localpv", "cert-manager", "metallb", "metrics-server"),
        ("trust-acme-issuers", "trust-metallb-config"),
        trust_clients.get_kubeconfig,
        check_credentials=check_cert_manager_record,
        load_environment=cert_manager_environment,
    ),
    StateScope("trust", "workload"): RootProfile(
        ("openbao", "openbao-restore", "external-secrets", "zot", "headlamp"),
        ("openbao-jobs", "talos-kms", "certificate-factory"),
        trust_clients.get_kubeconfig,
        stage_extra=stage_trust_workload,
    ),
    StateScope("backup", "workload"): RootProfile(
        (),
        ("garage",),
        backup_talos_install.get_kubeconfig,
        stage_extra=stage_openbao_readers,
    ),
    StateScope("backup", "infrastructure"): RootProfile(
        ("zfs-localpv", "metallb", "traefik", "external-secrets"),
        ("backup-metallb-config",),
        backup_talos_install.get_kubeconfig,
    ),
}


def profile_for(scope: StateScope) -> RootProfile:
    if scope not in PROFILES:
        raise bootstrap.PreflightError(f"No OpenTofu profile for {scope}")
    return PROFILES[scope]


def stage_inputs(scope: StateScope, work: Path) -> None:
    profile = profile_for(scope)
    cluster = ROOT / "clusters" / scope.cluster
    config = cluster / scope.directory
    values = (
        cluster
        / "helm/values"
        / ("workloads" if scope.kind == "workload" else "infrastructure")
    )
    for source in config.glob("*.tf"):
        shutil.copyfile(source, work / source.name)
    shutil.copyfile(config / ".terraform.lock.hcl", work / ".terraform.lock.hcl")
    for chart in profile.charts:
        pins = SHARED_PINS if chart in SHARED_CHARTS else config
        shutil.copyfile(pins / f"{chart}.json", work / f"{chart}.json")
        shutil.copyfile(values / f"{chart}.yaml", work / f"{chart}-values.yaml")
    for chart in profile.local_charts:
        shutil.copytree(cluster / "helm/charts" / chart, work / chart)
    if profile.stage_extra:
        profile.stage_extra(cluster, config, work)
