# The new pages (React) are built first, into insights/static/app/.
FROM node:26-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
RUN mkdir -p ../insights/static && npm run build

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
# Exact versions with hashes (requirements.in says why), so a changed or
# tampered package fails the build instead of shipping.
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY insights ./insights
COPY --from=frontend /build/insights/static/app ./insights/static/app
COPY main.py .
COPY CHANGELOG.md .

# Run as an unprivileged user.
RUN useradd --create-home app
USER app

# Cloud Run sets PORT. Two workers handle a school's traffic comfortably;
# threads let one worker wait on Canvas while serving another teacher.
CMD exec gunicorn --bind :${PORT:-8080} --workers 2 --threads 4 --timeout 120 main:app
