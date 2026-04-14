FROM python:3.11-slim AS builder

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Builder only needs pymupdf for index generation
COPY requirements.txt .
RUN pip install --no-cache-dir pymupdf==1.27.2

# Copy everything needed for index building
COPY app/ ./app/
COPY build_keywords.py .
COPY books/ ./books/

# Build the index from PDF
RUN python build_keywords.py --pdf books/DM2024.pdf --output data/sections_index.json

COPY export_pages.py .
RUN python export_pages.py books/DM2024.pdf

# ---- Final runtime image ----
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Install build tools for llama-cpp-python compilation + curl for health checks
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential curl \
    && rm -rf /var/lib/apt/lists/*

# Install runtime dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy app code
COPY app/ ./app/
COPY templates/ ./templates/
COPY main.py .

# Copy built data from builder
COPY --from=builder /app/data/ ./data/

# Create models directory (mounted at runtime)
RUN mkdir -p /models

EXPOSE 8000

CMD ["python", "main.py"]
