"""Select cluster credentials and stage the public inputs for each OpenTofu root."""

import json
import shutil
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from textwrap import indent

import yaml

import trust_certificates
import trust_clients
from homelab.openbao_consumers import load_consumers
from homelab.secret_inventory import load_inventory
from homelab.secret_references import DECLARATION_COMMENT
from homelab.talos import bootstrap
from tofu_key import ROOT, StateScope

SHARED_HELM = ROOT / "clusters/common/helm"
SHARED_PINS = SHARED_HELM / "pins"
SHARED_CHARTS = (
    "zfs-localpv",
    "cert-manager",
    "metallb",
    "metrics-server",
    "external-secrets",
    "headlamp",
)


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
    check_credentials: Callable[[], None] | None = None
    load_environment: Callable[[], dict[str, str]] | None = None
    stage_extra: Callable[[Path, Path, Path], None] | None = None


def stage_trust_workload(cluster: Path, config: Path, work: Path) -> None:
    (work / "certificate-publishers.generated.json").write_text(
        json.dumps(trust_certificates.helm_values(load_inventory()))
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
    # OpenTofu passes the cluster objects straight through to Helm.
    kms = json.loads((config / "talos-kms.json").read_text())
    for registration in kms["clusters"].values():
        registration.pop("declaredIn", None)
    (work / "talos-kms.json").write_text(json.dumps(kms, indent=2) + "\n")


def _copy_helm_input(source: str | Path, destination: str | Path) -> None:
    # Repository links must not change Helm values or local chart digests.
    path = Path(source)
    if path.suffix in {".yaml", ".yml", ".tpl"}:
        content, count = DECLARATION_COMMENT.subn("", path.read_bytes().decode())
        if count:
            Path(destination).write_bytes(content.encode())
            return
    shutil.copy2(source, destination)


def stage_headlamp_viewer(scope: StateScope, path: Path) -> None:
    # Helm replaces lists across values files. Splice the viewer into the same
    # extraManifests list, preserving the exact values text tracked by OpenTofu.
    values = path.read_text()
    marker = "  - ${headlamp_viewer}\n"
    if values.count(marker) != 1:
        raise ValueError(f"{scope}: expected one Headlamp viewer entry")
    viewer = (SHARED_HELM / "values/headlamp-viewer.yaml").read_text()
    manifests = indent(viewer.replace("${cluster}", scope.cluster), "  ")
    path.write_text(values.replace(marker, manifests))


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
        ROOT / "clusters/common/helm/charts/openbao-readers",
        work / "openbao-readers",
        copy_function=_copy_helm_input,
    )


PROFILES = {
    StateScope("trust", "infrastructure"): RootProfile(
        ("zfs-localpv", "cert-manager", "metallb", "metrics-server"),
        ("trust-acme-issuers", "trust-metallb-config"),
        check_credentials=check_cert_manager_record,
        load_environment=cert_manager_environment,
    ),
    StateScope("trust", "workload"): RootProfile(
        ("openbao", "openbao-restore", "external-secrets", "zot", "headlamp"),
        ("openbao-jobs", "talos-kms", "certificate-factory"),
        stage_extra=stage_trust_workload,
    ),
    StateScope("backup", "workload"): RootProfile(
        ("headlamp",),
        ("garage",),
        stage_extra=stage_openbao_readers,
    ),
    StateScope("backup", "infrastructure"): RootProfile(
        (
            "zfs-localpv",
            "metallb",
            "traefik",
            "external-secrets",
            "cert-manager",
            "metrics-server",
        ),
        ("backup-metallb-config",),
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
        destination = work / f"{chart}-values.yaml"
        _copy_helm_input(values / f"{chart}.yaml", destination)
        if chart == "headlamp":
            stage_headlamp_viewer(scope, destination)
    for chart in profile.local_charts:
        shutil.copytree(
            cluster / "helm/charts" / chart,
            work / chart,
            copy_function=_copy_helm_input,
        )
    if profile.stage_extra:
        profile.stage_extra(cluster, config, work)
