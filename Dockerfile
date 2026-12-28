# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    ENVJOURNAL_DB_PATH=/data/db.sqlite3

WORKDIR /app

# libfreetype/libgomp нужны Matplotlib; curl используется для healthcheck.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        curl libfreetype6 libgomp1 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /data /app/media \
    && chown -R appuser:appuser /app /data
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/login/ || exit 1

CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py seed_demo --if-empty && python manage.py runserver 0.0.0.0:8000"]
