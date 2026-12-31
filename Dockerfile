FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH=/app/.venv/bin:$PATH
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN python -m pip install --no-cache-dir uv==0.13.15 && uv sync --locked --no-dev --extra ui --extra retrieval --no-cache && useradd -m -u 10001 mesh
COPY aegis_mesh ./aegis_mesh
COPY .streamlit ./.streamlit
COPY dashboard ./dashboard
COPY reports ./reports
USER mesh
CMD ["python","-m","uvicorn","aegis_mesh.main:app","--host","0.0.0.0","--port","8000"]
