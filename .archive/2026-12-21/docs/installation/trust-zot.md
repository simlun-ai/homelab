# Verify Zot on Trust

The [Trust workload root](trust-openbao.md#plan-and-apply) deploys one
replica with a 20 GiB `trust-zfs-retain` claim on `trust-data`. Zot
terminates HTTPS on `registry.k8s-aux.simlun.se` (`10.10.0.201`). LAN
clients can pull anonymously. Only `publisher` can create and update
images under `homelab/**`.

## Enroll the publisher

OpenBao holds the [publisher password](../../../../secrets/openbao/workload-kv/trust/zot/publisher-password.yaml)
and a [bcrypt verifier](../../../../secrets/openbao/workload-kv/trust/zot/publisher-verifier.yaml).
ESO reads only the verifier into `zot-publisher`. Zot waits for that
Secret and its certificate.

After data loss, [restore OpenBao](../../../../runbooks/trust-openbao-restore.md)
before checking credentials. For first setup, [bootstrap access](../../../../runbooks/trust-workload-secrets.md#deploy-and-bootstrap)
and [review missing entries](../../../../runbooks/trust-workload-secrets.md#check-and-seed).
Seeding affects the entire inventory. Skip it if both Zot entries are
`PRESENT` and no other creation is needed.

In a [Trust admin shell](02-trust.md#open-an-admin-shell), check delivery,
the bound claim and the `zot-https` address.

```zsh
kubectl -n zot wait --for=condition=Ready externalsecret/zot-publisher certificate/zot --timeout=5m &&
  kubectl -n zot rollout status statefulset/zot --timeout=5m &&
  kubectl -n zot get pvc,service
```

Expect HTTP 401 or 403 for an anonymous upload attempt.

```zsh
curl -sS -o /dev/null -w '%{http_code}\n' -X POST \
  https://registry.k8s-aux.simlun.se/v2/homelab/zot-verification/blobs/uploads/
```

## Publish the first image

For an empty registry or a planned image update, use Docker Buildx on
the operator workstation. Run from the homelab root with verified tmpfs
on `/dev/shm`. The temporary Docker configuration is removed on exit.

```bash
bash <<'BASH'
set -euo pipefail
umask 077
registry=registry.k8s-aux.simlun.se
export DOCKER_CONFIG
DOCKER_CONFIG=$(mktemp -d /dev/shm/trust-zot-docker.XXXXXXXX)
trap 'rm -rf -- "$DOCKER_CONFIG"' EXIT
make -s --no-print-directory -C clusters/trust openbao-secrets-zot-publisher |
  python3 -c 'import base64,json,sys; p=sys.stdin.buffer.read().rstrip(b"\n"); assert p, "Publisher password unavailable"; print(json.dumps({"auths": {sys.argv[1]: {"auth": base64.b64encode(b"publisher:" + p).decode("ascii")}}}))' \
    "$registry" >"$DOCKER_CONFIG/config.json"
docker buildx build --platform linux/arm64 --push \
  --file clusters/trust/containers/talos-kms/Dockerfile \
  --tag "$registry/homelab/talos-kms:$(git rev-parse --short HEAD)" \
  --metadata-file "$DOCKER_CONFIG/image.json" .
jq -er '."containerimage.digest"' "$DOCKER_CONFIG/image.json"
BASH
```

Use a credential-free OCI client, such as Talos containerd or Podman, to pull
`registry.k8s-aux.simlun.se/homelab/talos-kms@sha256:...` with the
reported digest. Recreate the Zot pod with a StatefulSet rollout restart
and repeat the pull by digest once it is ready to verify persistence.

The operator verified retained storage, HTTPS, denied anonymous upload
and an unauthenticated pull by digest after pod replacement on 2026-11-22.
