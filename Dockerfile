# Image unique de DocuSense (étape 12) : elle sert à l'API ET à l'interface Streamlit.
# Une seule image = les mêmes versions partout ; seule la commande de démarrage change
# (voir docker-compose.yml). Construite par :  docker compose build
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Tesseract avec le français et l'anglais (l'OCR de l'étape 3) ; libglib : nécessaire à OpenCV
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Les bibliothèques d'abord : cette couche reste en cache tant que requirements.txt ne change pas,
# donc modifier le code ne relance pas toute l'installation.
COPY requirements.txt requirements-ui.txt ./
RUN pip install -r requirements.txt -r requirements-ui.txt

# Le code (le reste est exclu par .dockerignore : .env, données, .venv, tests...)
COPY backend/ backend/
COPY frontend/ frontend/
COPY .streamlit/ .streamlit/

# On ne fait pas tourner l'application en administrateur (root) : bonne pratique de sécurité
RUN useradd --create-home --uid 1000 documind \
 && mkdir -p /data/storage && chown -R documind /data/storage
USER documind

EXPOSE 8000 8501
# Commande par défaut : l'API. Le service « ui » la remplace par Streamlit.
CMD ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
