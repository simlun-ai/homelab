# syntax=docker/dockerfile:1
FROM ubuntu:26.04 AS base
ENV DEBIAN_FRONTEND=noninteractive
WORKDIR /project
RUN rm -f /etc/apt/apt.conf.d/docker-clean
RUN --mount=type=cache,id=homelab-ci-apt-packages,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,id=homelab-ci-apt-lists,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends \
    bash ca-certificates git make openssl python3 python3-venv

FROM base AS helper-tools
ENV HOMELAB_VENV=/opt/homelab
COPY --link Makefile python.mk requirements.txt ./
COPY --link scripts/check_python.py ./scripts/
COPY --link tools/homelab-hsm/homelab_secrets/ ./tools/homelab-hsm/homelab_secrets/
RUN --mount=type=cache,id=homelab-ci-helpers-pip,target=/root/.cache/pip,sharing=locked \
    make python-tools

FROM helper-tools AS secrets-validate
COPY --link scripts/ ./scripts/
COPY --link clusters/ ./clusters/
COPY --link support/ ./support/
COPY --link secrets/ ./secrets/
RUN --network=none test ! -e secrets/wrapped && make -C secrets validate

FROM helper-tools AS kms-rehearsal-tools
ENV KMS_VENV=/opt/kms-rehearsal
COPY --link support/hsm/Makefile support/hsm/kms-rehearsal-requirements.txt ./support/hsm/
RUN --mount=type=cache,id=homelab-ci-kms-rehearsal-pip,target=/root/.cache/pip,sharing=locked \
    make -C support/hsm kms-rehearsal-tools

FROM base AS chart-tools
ADD --checksum=sha256:6cdf79e68da335e67f615c89c9ff090ff4733dbfef5ee8fd5f93ffbdd7460656 \
    https://get.helm.sh/helm-v4.3.3-linux-amd64.tar.gz /tmp/helm.tar.gz
RUN --network=none tar -xzf /tmp/helm.tar.gz -C /opt --strip-components=1 linux-amd64/helm

FROM kms-rehearsal-tools AS helpers
RUN --mount=type=cache,id=homelab-ci-apt-packages,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,id=homelab-ci-apt-lists,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends apache2-utils zsh
COPY --from=chart-tools /opt/helm /opt/helm
COPY --link support/ ./support/
COPY --link scripts/ ./scripts/
COPY --link tests/ ./tests/
COPY --link clusters/ ./clusters/
COPY --link secrets/ ./secrets/
COPY --link tools/homelab-hsm/homelab_secrets/scripts/ ./tools/homelab-hsm/homelab_secrets/scripts/
COPY --link tools/homelab-hsm/homelab_secrets/tests/ ./tools/homelab-hsm/homelab_secrets/tests/
ARG CI_MOCK_SWAP=0
RUN --network=none test ! -e secrets/wrapped && \
    "$HOMELAB_VENV/bin/python" -IB -c 'from importlib.util import find_spec; assert find_spec("grpc") is None' && \
    "$KMS_VENV/bin/python" -IB -c 'from importlib.util import find_spec; assert find_spec("boto3") is None' && \
    make -C secrets check-seed-tools && \
    TEST_HELM=/opt/helm make python-test && \
    make -C support/hsm kms-tls-rehearse

FROM base AS ups-tools
COPY --link python.mk ./
COPY --link support/ups/Makefile support/ups/requirements.txt support/ups/check-tools.py support/ups/ansible.cfg ./support/ups/
RUN --mount=type=cache,id=homelab-ci-ups-pip,target=/root/.cache/pip,sharing=locked \
    make -C support/ups tools

FROM ups-tools AS ups
COPY --link support/ups/inventory.yaml ./support/ups/inventory.yaml
COPY --link support/ups/ansible/ ./support/ups/ansible/
RUN --network=none make -C support/ups check-tools inventory syntax

FROM base AS syntax
COPY --link scripts/ ./scripts/
COPY --link tests/ ./tests/
COPY --link support/ ./support/
COPY --link ci/check-syntax.py ./ci/check-syntax.py
COPY --link clusters/ ./clusters/
RUN --network=none python3 -I -B ci/check-syntax.py

FROM base AS lint-tools
RUN --mount=type=cache,id=homelab-ci-ruff-pip,target=/root/.cache/pip,sharing=locked \
    python3 -m venv /ruff && /ruff/bin/python -m pip install ruff==0.17.2
ENV PATH="/ruff/bin:$PATH"

FROM lint-tools AS lint
COPY --link pyproject.toml ./
COPY --link scripts/ ./scripts/
COPY --link tests/ ./tests/
COPY --link support/ ./support/
COPY --link ci/check-syntax.py ./ci/check-syntax.py
COPY --link clusters/ ./clusters/
RUN --network=none ruff check --no-cache scripts tests support ci clusters && \
    ruff format --check --no-cache scripts tests support ci clusters

# Match the component's pinned checker and JavaScript runtime.
FROM node:24.19.0-bookworm-slim AS pyright-node
RUN npm install --global pyright@1.1.414

FROM kms-rehearsal-tools AS typecheck
COPY --from=pyright-node /usr/local/bin/node /usr/local/bin/node
COPY --from=pyright-node /usr/local/lib/node_modules/pyright /opt/pyright
COPY --link pyproject.toml ./
COPY --link scripts/ ./scripts/
COPY --link tests/ ./tests/
COPY --link support/ ./support/
COPY --link ci/check-syntax.py ./ci/check-syntax.py
COPY --link clusters/ ./clusters/
# Let Pyright resolve both sets of imports in this check only.
RUN --network=none PYTHONPATH=$("$KMS_VENV/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))') \
    node /opt/pyright/index.js --pythonpath "$HOMELAB_VENV/bin/python"

FROM base AS ansible-lint-tools
COPY --link support/ups/requirements.txt ./support/ups/requirements.txt
COPY --link ci/ansible-lint-requirements.txt ./ci/ansible-lint-requirements.txt
RUN --mount=type=cache,id=homelab-ci-ansible-lint-pip,target=/root/.cache/pip,sharing=locked \
    python3 -m venv /ansible-lint && \
    /ansible-lint/bin/python -m pip install \
      -r support/ups/requirements.txt -r ci/ansible-lint-requirements.txt && \
    /ansible-lint/bin/python -m pip check
ENV PATH="/ansible-lint/bin:$PATH"

FROM ansible-lint-tools AS ansible-lint
COPY --link support/ups/ansible.cfg support/ups/inventory.yaml support/ups/.ansible-lint ./support/ups/
COPY --link support/ups/ansible/ ./support/ups/ansible/
ENV ANSIBLE_CONFIG="/project/support/ups/ansible.cfg" \
    ANSIBLE_LOCAL_TEMP="/project/support/ups/.ansible/tmp"
RUN --network=none cd support/ups && ansible-lint --offline ansible inventory.yaml

FROM base AS talos-render
COPY --link python.mk ./
COPY --link clusters/common/ ./clusters/common/

FROM talos-render AS trust-render
COPY --link clusters/trust/ ./clusters/trust/
RUN --network=none make -C clusters/trust check-rendered

FROM talos-render AS backup-render
COPY --link clusters/backup/ ./clusters/backup/
RUN --network=none make -C clusters/backup check-rendered

FROM base AS trust-tools
COPY --link python.mk ./
COPY --link clusters/ ./clusters/
RUN make -C clusters/trust tools

FROM trust-tools AS trust-validate
RUN --network=none make -C clusters/trust validate

FROM helper-tools AS trust-native
COPY --link scripts/backup_identity.py scripts/cluster_clients.py scripts/rehearsal_swap.py scripts/trust_talos_secrets.py scripts/trust_talos_config.py scripts/trust_talos_credentials.py scripts/trust_talos_recovery.py scripts/trust_talos_admin.py ./scripts/
COPY --link scripts/homelab/talos/ ./scripts/homelab/talos/
COPY --link scripts/homelab/trust_kms/registration.py ./scripts/homelab/trust_kms/
COPY --link clusters/ ./clusters/
COPY --from=trust-tools /project/clusters/trust/bin/ ./clusters/trust/bin/
COPY --link tests/trust_talos_native.py ./tests/
ARG CI_MOCK_SWAP=0
RUN --mount=type=tmpfs,target=/run/trust-native,size=16777216 \
    --network=none sh -ec 'make -C clusters/trust check-tools check-rendered; \
    "$HOMELAB_VENV/bin/python" -I -B tests/trust_talos_native.py \
      --talosctl /project/clusters/trust/bin/talosctl --ram-root /run/trust-native'
