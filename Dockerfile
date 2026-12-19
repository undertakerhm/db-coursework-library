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

CMD ["python", "-m", "library.migrate", "--seed"]
