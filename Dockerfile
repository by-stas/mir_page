# syntax=docker/dockerfile:1

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    KLASS_DATA_DIR=/data

WORKDIR /app

RUN useradd --system --create-home --home-dir /home/skillhub --uid 10001 skillhub \
    && mkdir -p /data \
    && chown -R skillhub:skillhub /app /data

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint
RUN chmod +x /usr/local/bin/docker-entrypoint

COPY --chown=skillhub:skillhub . .

USER skillhub
EXPOSE 8000
EXPOSE 443

ENTRYPOINT ["docker-entrypoint"]
