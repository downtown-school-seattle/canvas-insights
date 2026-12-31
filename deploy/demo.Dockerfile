# The public demo: Insights against a pretend Canvas with invented people (scripts/demo.py), nothing real behind
# it. Built only by `python3 scripts/setup.py demo` (deploy/demo.cloudbuild.yaml), into its own Cloud Run service
# with no secrets and no settings from the school's copy. Its ignore file, demo.Dockerfile.dockerignore, keeps
# the demo's scripts and the fakes it runs on, which the school's image leaves out.
FROM node:26-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
RUN mkdir -p ../insights/static && npm run build

FROM node:26-slim AS docket
WORKDIR /build/docket/web
COPY docket/web/package.json docket/web/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY docket/web ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DEMO_PUBLIC=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY insights ./insights
COPY --from=frontend /build/insights/static/app ./insights/static/app
COPY docket ./docket
COPY --from=docket /build/insights/static/docket ./insights/static/docket
COPY main.py CHANGELOG.md ./
COPY scripts ./scripts
COPY tests/__init__.py tests/fake_canvas.py tests/fake_sky.py tests/fake_directory.py ./tests/
RUN useradd --create-home app
USER app
# One worker: the demo keeps everything in memory, so every visitor must reach the same one. It starts fresh
# every DEMO_RESET_MINUTES (scripts/demo.py), so what visitors type doesn't last.
CMD exec gunicorn --bind :${PORT:-8080} --workers 1 --threads 8 --timeout 120 scripts.demo:app
