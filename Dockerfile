FROM python:3.11-slim AS builder

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir pymupdf==1.27.2

COPY app/ ./app/
COPY scripts/ ./scripts/
COPY books/ ./books/

RUN python scripts/build.py --pdf books/DM2024.pdf --output data/sections_index.json --pages-dir data/pages

FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY templates/ ./templates/
COPY static/ ./static/
COPY main.py .

COPY --from=builder /app/data/ ./data/

RUN mkdir -p /models

EXPOSE 8000

CMD ["python", "main.py"]
