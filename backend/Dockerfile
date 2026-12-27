FROM python:3.12-slim
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /srv/backend
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy

# Les dépendances d'abord : elles restent en cache quand seul le code change.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app

ENV PATH="/srv/backend/.venv/bin:$PATH"
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
