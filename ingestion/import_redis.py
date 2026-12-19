"""
Étape 3 de l'ingestion : MongoDB -> API de contrôle -> Redis

    python ingestion/import_redis.py

Redis n'est jamais la source de vérité et ne lit jamais les fichiers : l'API efface
ses clés calculées (ruche:*, risque:*, synthese:*) et les recalcule depuis MongoDB.
À relancer aussi après une panne de Redis : rien n'est perdu.
"""

from commun import attendre_api, requete

attendre_api()
print("IMPORT REDIS  ->  recalcul depuis MongoDB")
rep = requete("POST", "/admin/redis/reconstruire")
print(f"  clés effacées avant recalcul : {rep['cles_effacees']}")
print(f"  ruches du référentiel        : {rep['ruches_referentiel']}")
print(f"  états ruche:<code> calculés  : {rep['etats_calcules']}  (TTL 24 h)")
print(f"  classements risque:<site>    : {rep['sites']}  (TTL 1 h)")
print()
print("  Ruches les plus à risque (score : surchauffe + air sec + perte de poids)")
for i, r in enumerate(rep["top_risques"], 1):
    print(f"    {i}. {r['ruche']}  {r['site']:<14} score {r['score']}")
print()
print(f"IMPORT REDIS : TERMINE -> {rep['etats_calcules']} états de ruche, {rep['sites']} classements")
