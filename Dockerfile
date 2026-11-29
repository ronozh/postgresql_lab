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

COPY alembic.ini .
COPY alembic ./alembic
COPY scripts ./scripts
COPY app ./app

# Runs migrations, then uvicorn (see the script). Run through `sh` so it
# doesn't depend on the file's executable bit surviving a checkout.
# CMD (not ENTRYPOINT) so `docker compose run api alembic ...` can replace it.
CMD ["sh", "scripts/entrypoint.sh"]
