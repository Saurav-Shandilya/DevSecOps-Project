FROM python:3.12-slim-bookworm AS fixtures
RUN apt-get update -qq && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY examples/phase3 /examples/phase3
RUN python /examples/phase3/build_catalog.py /fixtures --seeds /remediation-seeds

FROM python:3.12-slim-bookworm AS workflow-linter
ARG TARGETARCH
RUN python -c 'import hashlib, io, sys, tarfile, urllib.request; arch=sys.argv[1]; digests={"amd64":"8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8", "arm64":"325e971b6ba9bfa504672e29be93c24981eeb1c07576d730e9f7c8805afff0c6"}; payload=urllib.request.urlopen(f"https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_{arch}.tar.gz", timeout=30).read(4000000); assert hashlib.sha256(payload).hexdigest() == digests[arch]; archive=tarfile.open(fileobj=io.BytesIO(payload)); open("/actionlint", "wb").write(archive.extractfile("actionlint").read())' "$TARGETARCH" \
    && chmod 0755 /actionlint

FROM python:3.12-slim-bookworm AS base
COPY --from=workflow-linter /actionlint /usr/local/bin/actionlint
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/services/api
COPY services/api/requirements*.txt /app/services/api/
RUN pip install --no-cache-dir -r services/api/requirements.txt
COPY services/api/pipeline-requirements.in /app/services/api/
RUN pip install --no-cache-dir --timeout 40 --retries 5 -r services/api/pipeline-requirements.in
COPY services/api/devsecops /app/services/api/devsecops
COPY migrations /app/migrations
COPY --from=fixtures /fixtures /app/fixtures
COPY alembic.ini pyproject.toml /app/
RUN groupadd --gid 10001 service && useradd --uid 10001 --gid service --no-create-home service
USER service

FROM base AS test
USER root
RUN pip install --no-cache-dir -r services/api/requirements-dev.txt
COPY services/api/tests /app/services/api/tests
USER service

FROM base AS runtime
CMD ["uvicorn", "devsecops.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]

FROM base AS remediation-writer
USER root
RUN apt-get update -qq && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY --from=fixtures --chown=10001:10001 /remediation-seeds /repository-data
USER service
CMD ["uvicorn", "devsecops.remediation.writer:app", "--host", "0.0.0.0", "--port", "8500", "--no-access-log"]
