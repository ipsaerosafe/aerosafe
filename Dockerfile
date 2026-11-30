# AeroSafe — image Docker multi-étapes.
#   base : Python + dépendances d'exécution (partagée)
#   dev  : + outils de test/qualité, rechargement à chaud, code monté
#   prod : code copié, utilisateur non-root, healthcheck (cible par défaut)
# Choisir l'étape avec --target (ou "target:" dans docker-compose).

FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

EXPOSE 8000


# --- Développement -------------------------------------------------------
FROM base AS dev

ENV ENVIRONMENT=development

COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt

# Le code n'est pas copié : docker-compose.dev.yml monte le dépôt dans
# /app pour que uvicorn --reload voie chaque modification.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--reload", "--reload-dir", "app"]


# --- Production ----------------------------------------------------------
FROM base AS prod

ENV ENVIRONMENT=production

COPY app ./app
COPY scripts ./scripts
COPY data/.gitkeep ./data/.gitkeep

RUN useradd --create-home --uid 10001 aerosafe \
    && chown -R aerosafe:aerosafe /app
USER aerosafe

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
