"""
Étape 2 de l'ingestion : données terrain et capteurs -> API de contrôle -> MongoDB

    python ingestion/import_mongo.py

inspections_generees.json -> /inspections (collection inspections ; alerte Redis si « critique »)
mesures.json              -> /mesures     (collection measures ; dernier état et risque dans Redis)
Les fichiers JSON sont lus puis envoyés par lots (TAILLE_LOT documents par requête).
Relançable : upsert $setOnInsert + index uniques -> aucun doublon.
"""

from commun import Rapport, attendre_api, lire_json

attendre_api()
rapport = Rapport("IMPORT MONGODB")
rapport.envoyer("inspections_generees.json", "/inspections", lire_json("inspections_generees.json"))
rapport.envoyer("mesures.json", "/mesures", lire_json("mesures.json"))
rapport.afficher()
