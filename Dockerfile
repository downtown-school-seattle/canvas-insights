FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY insights ./insights
COPY main.py .
COPY CHANGELOG.md .

# Run as an unprivileged user.
RUN useradd --create-home app
USER app

# Cloud Run sets PORT. Two workers handle a school's traffic comfortably;
# threads let one worker wait on Canvas while serving another teacher.
CMD exec gunicorn --bind :${PORT:-8080} --workers 2 --threads 4 --timeout 120 main:app
