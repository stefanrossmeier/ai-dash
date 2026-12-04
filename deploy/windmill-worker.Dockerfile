# The prebuilt CE base has separate terms, including modification/wrapping
# restrictions. This build template is not image redistribution clearance.
# See THIRD_PARTY_NOTICES.md and docs/PUBLICATION.md before releasing an image.
ARG WM_IMAGE=ghcr.io/windmill-labs/windmill:1.896.0@sha256:d20adbe192be6a62fa38ce74208423350f614663fc211bdd75ae3e13a41330a6
FROM ${WM_IMAGE}
USER root
ENV AI_DASH_HOME=/opt/ai-dash
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends git openssh-client \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/ai-dash
COPY pyproject.toml uv.lock README.md LICENSE THIRD_PARTY_NOTICES.md .python-version ./
COPY src ./src
COPY config ./config
COPY assets ./assets
RUN uv sync --frozen --no-dev --python 3.12
WORKDIR /tmp
