"""
Étape 4 de l'ingestion : vérification finale

    python ingestion/verifier_ingestion.py

Compare ce que contiennent les bases (GET /stats de l'API) avec les fichiers de data/ :
chaque ligne de fichier doit se retrouver UNE fois, et une seule, dans sa base.
"""

import sys

from commun import attendre_api, lire_json, requete

attendre_api()
s = requete("GET", "/stats")
nb_ruches = len(lire_json("ruches.json"))
nb_sites = len(lire_json("sites.json"))

attendus = [  # (base, objet, nombre importé trouvé, nombre de lignes dans le fichier, fichier)
    ("PostgreSQL", "site", s["postgres"]["site"]["import"], nb_sites, "sites.json"),
    ("PostgreSQL", "cooperative", s["postgres"]["cooperative"]["import"], len(lire_json("cooperatives.json")), "cooperatives.json"),
    ("PostgreSQL", "apiculteur", s["postgres"]["apiculteur"]["import"], len(lire_json("apiculteurs.json")), "apiculteurs.json"),
    ("PostgreSQL", "ruche", s["postgres"]["ruche"]["import"], nb_ruches, "ruches.json"),
    ("PostgreSQL", "recolte", s["postgres"]["recolte"]["import"], len(lire_json("recoltes.json")), "recoltes.json"),
    ("MongoDB", "hives (copie)", s["mongodb"]["hives"]["import"], nb_ruches, "ruches.json"),
    ("MongoDB", "inspections", s["mongodb"]["inspections"]["import"], len(lire_json("inspections_generees.json")), "inspections_generees.json"),
    ("MongoDB", "measures", s["mongodb"]["measures"]["import"], len(lire_json("mesures.json")), "mesures.json"),
    ("Redis", "ruche:<code>", s["redis"]["ruche:*"], nb_ruches, "1 par ruche"),
    ("Redis", "risque:<site>", s["redis"]["risque:*"], nb_sites, "1 par site"),
]

print("VERIFICATION DE L'INGESTION : bases = fichiers ?")
print()
print(f"{'Base':<12}{'Table / collection / clé':<26}{'En base':>10}{'Attendu':>10}   {'Source':<28}Résultat")
print("-" * 100)
ok = True
for base, objet, trouve, attendu, source in attendus:
    bon = trouve == attendu
    ok &= bon
    print(f"{base:<12}{objet:<26}{trouve:>10,}{attendu:>10,}   {source:<28}{'OK' if bon else 'ECART'}".replace(",", " "))
print("-" * 100)
for nom, n in s["doublons"].items():
    ok &= n == 0
    print(f"Doublons {nom:<35}: {n}")
print()
print("Contenu total (avec les données du jour 1) :",
      ", ".join(f"{c} {v['total']:,}".replace(",", " ") for c, v in s["mongodb"].items()))
print()
print("INGESTION REUSSIE : chaque donnée est dans sa base, une seule fois" if ok else "INGESTION EN ECHEC")
sys.exit(0 if ok else 1)
