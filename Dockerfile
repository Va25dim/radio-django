FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    libreoffice-writer-nogui fonts-dejavu-core \
    && pip install --no-cache-dir --root-user-action=ignore \
    django django-jazzmin httpx beautifulsoup4 pillow reportlab openpyxl python-docx \
    && rm -rf /var/lib/apt/lists/*
