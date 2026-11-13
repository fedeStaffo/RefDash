# Single-container image: FastAPI (internal, 127.0.0.1:8000) + Streamlit (public).
# The browser only ever reaches Streamlit; the API is not exposed publicly.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app

# uv is the project's package manager.
RUN pip install --no-cache-dir uv

# Install dependencies first for better layer caching. uv.lock is copied when
# present (the * keeps the build working even if it is absent).
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --no-install-project

# App code.
COPY . .

# The platform may inject $PORT; Streamlit binds it. 8501 is the local default.
EXPOSE 8501

CMD ["bash", "scripts/start.sh"]
