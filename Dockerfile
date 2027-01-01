FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/home/smartbasket

WORKDIR /app
RUN useradd --create-home --uid 10001 smartbasket

# Keep dependency installation cached across code and data changes.
COPY requirements-app.txt ./
RUN python -m pip install --no-cache-dir -r requirements-app.txt && python -m pip check

COPY backend/*.py ./backend/
COPY src/__init__.py src/config.py src/database.py src/services.py ./src/
COPY frontend/public/ ./frontend/public/
COPY outputs/final_model_selection/*.csv ./outputs/final_model_selection/

# The nine precomputed tables are private. Only publish this image to a private registry.
COPY data/serving/*.parquet ./data/serving/

USER smartbasket
RUN python -c "from backend.storefront import app" && python -m backend.schemas

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/api/v1/health', timeout=8).close()"]

CMD ["python", "-m", "uvicorn", "backend.storefront:app", "--host", "0.0.0.0", "--port", "8000"]
