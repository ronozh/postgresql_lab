FROM python:3.12-slim

# Unbuffered output: log lines reach `docker compose logs` right away instead
# of sitting in a buffer. No .pyc files: they only clutter a container.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /code

# Copy requirements before the code. Docker caches this layer, so editing a
# .py file doesn't re-run pip install.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# 0.0.0.0 so the port is reachable from outside the container.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
