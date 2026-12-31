FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY factmill ./factmill
COPY scripts ./scripts
COPY data ./data
COPY deliverables/samples.jsonl ./deliverables/samples.jsonl
# Seed the catalogue with the facts the measured run kept, then serve.
RUN python scripts/seed_catalogue.py --jsonl deliverables/samples.jsonl --db data/catalogue.db --skip-topic octopus
EXPOSE 7860
CMD ["uvicorn", "factmill.service:app", "--host", "0.0.0.0", "--port", "7860", "--workers", "1"]
