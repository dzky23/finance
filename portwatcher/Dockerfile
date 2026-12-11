FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Europe/Vienna \
    PORTWATCHER_CONFIG_DIR=/app/config \
    PORTWATCHER_DATA_DIR=/app/data

RUN apt-get update && apt-get install -y --no-install-recommends tzdata curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY portwatcher ./portwatcher

# config/ und data/ kommen als Volumes von außen
RUN useradd -m -u 1000 portwatcher && mkdir -p /app/data /app/config && chown -R portwatcher /app
USER portwatcher

EXPOSE 8501
CMD ["python", "-m", "portwatcher", "worker"]
