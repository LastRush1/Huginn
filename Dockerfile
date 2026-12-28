FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HUGINN_HOST=0.0.0.0 \
    HUGINN_PORT=8000

WORKDIR /app

# Create non-root user (compatible with Hugging Face Spaces & production best practices)
RUN useradd -m -u 1000 huginn

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY run.py ./
COPY huginn ./huginn
COPY static ./static

RUN mkdir -p /app/data && chown -R huginn:huginn /app

USER huginn

EXPOSE 8000

CMD ["python", "run.py"]
