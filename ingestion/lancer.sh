#!/bin/sh
# Ordre imposé (docs/gouvernance.pdf §3) : référentiel, puis terrain/capteurs, puis Redis, puis contrôle.
# « set -e » : si une étape échoue, les suivantes ne sont pas lancées.
set -e
echo "=== 1/4 PostgreSQL ===";   python import_postgres.py
echo; echo "=== 2/4 MongoDB ===";  python import_mongo.py
echo; echo "=== 3/4 Redis ===";    python import_redis.py
echo; echo "=== 4/4 Vérification ==="; python verifier_ingestion.py
