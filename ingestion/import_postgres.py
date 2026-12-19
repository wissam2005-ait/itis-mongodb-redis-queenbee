"""
Étape 1 de l'ingestion : référentiel -> API de contrôle -> PostgreSQL

    python ingestion/import_postgres.py

Ordre imposé par les clés étrangères : sites, coopératives, apiculteurs, ruches, récoltes.
Les ruches sont aussi copiées par l'API dans MongoDB (collection hives).
Relançable : une donnée déjà présente est ignorée (ON CONFLICT DO NOTHING).
"""

from commun import Rapport, attendre_api, lire_json

attendre_api()
rapport = Rapport("IMPORT POSTGRESQL")
rapport.envoyer("sites.json", "/sites", lire_json("sites.json"))
rapport.envoyer("cooperatives.json", "/cooperatives", lire_json("cooperatives.json"))
rapport.envoyer("apiculteurs.json", "/apiculteurs", lire_json("apiculteurs.json"))
rapport.envoyer("ruches.json", "/ruches", lire_json("ruches.json"))
rapport.envoyer("recoltes.json", "/recoltes", lire_json("recoltes.json"))
rapport.afficher()
