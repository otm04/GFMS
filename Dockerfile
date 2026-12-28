FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
COPY pyproject.toml alembic.ini ./
COPY gfms ./gfms
COPY migrations ./migrations
RUN useradd --create-home gfms && chown -R gfms:gfms /app
USER gfms
EXPOSE 8000
CMD ["sh", "-c", "python -m alembic upgrade head && exec python -m uvicorn gfms.main:create_app --factory --host 0.0.0.0 --port 8000"]
