FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp/matplotlib
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY sales_report/ sales_report/
COPY config.yaml .

# Runs once and exits - Cloud Run Jobs / Cloud Scheduler handle the timing.
ENTRYPOINT ["python", "-m", "sales_report.main", "--config", "config.yaml", "--json-logs"]
