FROM python:3.11-slim

# poppler for pdftotext, tesseract + ara for scans, fonts for the reportlab fixtures
RUN apt-get update && apt-get install -y --no-install-recommends \
        poppler-utils tesseract-ocr tesseract-ocr-ara fonts-noto-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-dev.txt requirements.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY . .

ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "invoice_extract.api:app", "--host", "0.0.0.0", "--port", "8000"]
