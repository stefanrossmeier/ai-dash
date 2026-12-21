# The prebuilt CE base has separate terms, including modification/wrapping
# restrictions. This build template is not image redistribution clearance.
# See THIRD_PARTY_NOTICES.md and docs/PUBLICATION.md before releasing an image.
ARG WM_IMAGE=ghcr.io/windmill-labs/windmill:1.899.0@sha256:a3877997739da0413f3ca64170a36b0adef9a7ed0b334601ef2768cec45bfd38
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
# Dedicated shell/Python jobs do not use Go, Docker, Helm,
# Kubernetes, AWS, npm or bundled
# example dependency caches. Removing them removes their vulnerable copies;
# it does not suppress scanner findings. Windmill, nsjail, bash and uv remain.
RUN rm -rf /usr/local/aws-cli /usr/local/bin/aws /usr/local/bin/aws_completer \
      /usr/lib/node_modules/npm /usr/bin/npm /usr/bin/npx \
      /usr/local/bin/npm /usr/local/bin/npx \
      /usr/local/go /usr/local/bin/docker /usr/local/bin/helm \
      /kubectl /usr/local/bin/kubectl /usr/local/bin/crane \
      /tmp/windmill/cache_nomount /tmp/windmill/cache/uv \
    && uv cache clean
WORKDIR /tmp
