# The new pages (React) are built first, into insights/static/app/.
FROM node:26-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
RUN mkdir -p ../insights/static && npm run build

# Docket's screens (docket/web), a separate build into insights/static/docket/.
FROM node:26-slim AS docket
WORKDIR /build/docket/web
COPY docket/web/package.json docket/web/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY docket/web ./
RUN npm run build

FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
# Exact versions with hashes (requirements.in says why), so a changed or
# tampered package fails the build instead of shipping.
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY insights ./insights
COPY --from=frontend /build/insights/static/app ./insights/static/app
COPY docket ./docket
COPY --from=docket /build/insights/static/docket ./insights/static/docket
COPY main.py .
COPY CHANGELOG.md .

# Run as an unprivileged user.
RUN useradd --create-home app
USER app

# Cloud Run sets PORT. One worker, so every request on an instance shares the
# short-lived memory of what was last read from Canvas (Student support's read
# of every course, above all); plenty of threads, since nearly all the time is
# spent waiting on Canvas, not computing.
CMD exec gunicorn --bind :${PORT:-8080} --workers 1 --threads 16 --timeout 120 main:app
