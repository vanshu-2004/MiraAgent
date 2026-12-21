FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV MIRA_HOSTED=1

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

RUN useradd -m mira && mkdir -p /data && chown mira:mira /data
COPY app.py booking.py mira.py concierge.py hotel.json ./

COPY frontend/ ./frontend/

ENV MIRA_DATA_DIR=/data

USER mira

EXPOSE 10000

CMD ["sh", "-c", "exec python -m uvicorn app:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1"]