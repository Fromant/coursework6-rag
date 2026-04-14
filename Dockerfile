FROM python:3.11-slim AS builder

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install all dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app/ ./app/
COPY templates/ ./templates/
COPY build_keywords.py .
COPY books/ ./books/

# Build the index from PDF
RUN python build_keywords.py --pdf books/DM2024.pdf --output data/sections_index.json

# Export page images
RUN mkdir -p data/pages && python -c "\
import fitz, os; \
pdf = fitz.open('books/DM2024.pdf'); \
[page.get_pixmap(matrix=fitz.Matrix(2,2)).save(f'data/pages/page_{i+1:04d}.png') for i, page in enumerate(pdf)]; \
pdf.close(); \
print(f'Exported {len(pdf)} pages')"

# ---- Final runtime image ----
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy runtime dependencies and app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY templates/ ./templates/
COPY main.py .

# Copy built data from builder
COPY --from=builder /app/data/ ./data/

# Create models directory (mounted at runtime)
RUN mkdir -p /models

EXPOSE 8000

CMD ["python", "main.py"]
