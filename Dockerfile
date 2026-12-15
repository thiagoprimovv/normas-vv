FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DADOS=/dados PUBLICO=/publico OMP_THREAD_LIMIT=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr-por tesseract-ocr && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir "lxml>=6,<7" "requests>=2.32,<3" "pypdf>=6,<7" "uvicorn>=0.35,<1" "starlette>=0.47,<1"
USER 10001:10001
CMD ["python","coleta.py"]
