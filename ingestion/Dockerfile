# Service d'ingestion à usage unique : bibliothèque standard Python uniquement
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8
WORKDIR /ingestion
COPY commun.py import_postgres.py import_mongo.py import_redis.py verifier_ingestion.py lancer.sh ./
RUN useradd --create-home --uid 1000 ingestion
USER ingestion
CMD ["sh", "lancer.sh"]
