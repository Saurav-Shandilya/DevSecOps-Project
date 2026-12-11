FROM python:3.12-slim-bookworm AS fixtures
RUN apt-get update -qq && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY examples/phase3 /examples/phase3
RUN python /examples/phase3/build_catalog.py /fixtures --seeds /remediation-seeds

FROM python:3.12-slim-bookworm AS base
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
