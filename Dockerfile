# Debian slim, not Alpine: pypdfium2, Pillow, and cryptography publish glibc wheels.
# Python 3.12.16 on bookworm, digest pinned 2026-12-13.
FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS build

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

COPY requirements.lock /tmp/requirements.lock
RUN pip install --require-hashes --no-deps -r /tmp/requirements.lock \
    && pip uninstall -y pip setuptools wheel

FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}" \
    PYTHONPATH=/app/src \
    CONTRACTIQ_DATA_DIR=/var/lib/contractiq \
    HOME=/tmp

RUN apt-get update \
    && apt-get install -y --no-install-recommends libstdc++6 libatomic1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 contractiq \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin contractiq \
    && mkdir -p /var/lib/contractiq /app \
    && chown contractiq:contractiq /var/lib/contractiq \
    && command -v setpriv >/dev/null

COPY --from=build /opt/venv /opt/venv
COPY src /app/src
COPY prompts /app/prompts
COPY docker/entrypoint.sh /usr/local/bin/contractiq-entrypoint
COPY docker/init-storage.sh /usr/local/bin/contractiq-init-storage

RUN chmod 0555 /usr/local/bin/contractiq-entrypoint /usr/local/bin/contractiq-init-storage \
    && chmod -R a-w /app /opt/venv

USER 10001:10001
WORKDIR /app
ENTRYPOINT ["/usr/local/bin/contractiq-entrypoint"]
CMD ["python", "-m", "uvicorn", "contractiq.api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
