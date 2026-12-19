FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# Спочатку лише залежності, щоб Docker кешував цей шар між збірками.
# Ставимо й dev-залежності: той самий образ використовується для запуску тестів.
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

COPY . .

EXPOSE 8000

# Під час старту: міграції, демо-дані (лише якщо база порожня), потім API.
CMD ["sh", "-c", "python -m library.migrate --seed && uvicorn library.api.main:create_app --factory --host 0.0.0.0 --port 8000"]
