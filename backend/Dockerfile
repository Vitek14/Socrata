FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System deps needed by docling / pymupdf / psycopg
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

# Docling pulls in torch.  The CPU-only wheels avoid downloading ~2 GB of
# CUDA libraries the container can never use: the container has no GPU, and
# the LLM runs in a separate process on the host.  torchvision must come
# from the same index, or it fails with "operator torchvision::nms does not
# exist".
RUN pip install --no-cache-dir \
        --extra-index-url https://download.pytorch.org/whl/cpu \
        "torch==2.14.0+cpu" \
        "torchvision==0.29.0+cpu" \
    && pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY scripts ./scripts
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini

RUN mkdir -p /app/storage/uploads /app/storage/media

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
