#!/bin/sh
# Compte de l'API de contrôle : moindre privilège.
# Il peut LIRE et INSÉRER, jamais modifier ni supprimer.
# Le mot de passe vient de la variable API_DB_PASSWORD (fichier .env, jamais commité).
set -e

psql -v ON_ERROR_STOP=1 -v pwd="$API_DB_PASSWORD" \
     --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'EOSQL'
CREATE ROLE queenbee_api LOGIN PASSWORD :'pwd';
GRANT CONNECT ON DATABASE queenbee TO queenbee_api;
GRANT USAGE ON SCHEMA public TO queenbee_api;
GRANT SELECT, INSERT ON site, cooperative, apiculteur, ruche, recolte TO queenbee_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO queenbee_api;
EOSQL
