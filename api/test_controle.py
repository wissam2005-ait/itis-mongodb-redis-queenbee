"""
Test de l'API de contrôle QueenBee (à lancer avec la pile démarrée : docker compose up -d)

    python api/test_controle.py

Vérifie, sur des données de TEST distinctes des vraies (site Test-99, ruches RU-90xx,
en-tête X-Origine: test), que l'API :
  valide, rejette, refuse l'injection « $ », vérifie les références, ignore les doublons,
  stocke des float, publie les alertes Redis, calcule le risque, et que son compte
  PostgreSQL ne peut pas supprimer.
À la fin, ne supprime QUE les données de test (filtre origine = 'test', jamais sans filtre).
Bibliothèque standard uniquement.
"""

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "http://127.0.0.1:8000"
RACINE = Path(__file__).resolve().parent.parent
ENV = dict(l.split("=", 1) for l in (RACINE / ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))
resultats = []


def appel(methode, route, corps=None):
    req = urllib.request.Request(API + route, method=methode,
                                 data=None if corps is None else json.dumps(corps).encode(),
                                 headers={"Content-Type": "application/json", "X-Origine": "test"})
    try:
        with urllib.request.urlopen(req, timeout=30) as rep:
            return rep.status, json.loads(rep.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _docker(*args):
    p = subprocess.run(["docker", "exec", *args], capture_output=True, text=True, encoding="utf-8")
    return (p.stdout + p.stderr).strip()


def verifier(nom, condition, detail):
    resultats.append(bool(condition))
    print(f"[{'OK ' if condition else 'KO '}] {nom:<58} {detail}")


def resume(r):
    return f"lus={r['lus']} inseres={r['inseres']} ignores={r['ignores']} rejetes={r['rejetes']}"


def nettoyer():
    """Supprime UNIQUEMENT les données de test (filtre origine = 'test', jamais sans filtre)."""
    pg = ("DELETE FROM recolte WHERE origine='test'; DELETE FROM ruche WHERE origine='test'; "
          "DELETE FROM apiculteur WHERE origine='test'; DELETE FROM cooperative WHERE origine='test'; "
          "DELETE FROM site WHERE origine='test';")
    _docker("queenbee-postgres", "psql", "-U", ENV["POSTGRES_USER"], "-d", "queenbee", "-q", "-c", pg)
    _docker("queenbee-mongodb", "mongosh", "queenbee", "--quiet", "--eval",
            "['measures','inspections','hives','rejets_ingestion'].forEach(c=>db[c].deleteMany({origine:'test'}))")
    _docker("queenbee-redis", "redis-cli", "DEL", "ruche:RU-9001", "risque:Test-99", "synthese:Test-99")


APIC = "00000000-0000-4000-8000-000000000099"
SITE = {"code": "Test-99", "nom": "Rucher de test", "ville": "Kolda", "pays": "Sénégal",
        "longitude": -14.9, "latitude": 12.9}
COOP = {"code": "COOP-99", "nom": "Cooperative de test", "site_code": "Test-99", "pays": "Sénégal",
        "date_creation": "2020-01-01"}
API_OK = {"id": APIC, "prenom": "Test", "nom": "Test", "email": "test.controle@example.org", "telephone": None,
          "role": "apiculteur", "cooperative_code": "COOP-99", "date_adhesion": "2024-01-01",
          "consentement_le": "2024-01-01T09:00:00Z"}
RUCHE = {"code": "RU-9001", "site": "Test-99", "cooperative": "COOP-99", "apiculteur_id": APIC,
         "espece": "Apis mellifera adansonii", "actif": True, "date_installation": "2024-03-01",
         "tags": ["test"], "position": {"type": "Point", "coordinates": [-14.9, 12.9]}}


def mesure(date, t=34.5, h=60.0, p=30.0, ruche="RU-9001"):
    return {"ruche_id": ruche, "date": date, "temperature": t, "humidite": h, "poids_kg": p}


nettoyer()   # au cas où un test précédent aurait été interrompu
print("Test de l'API de contrôle -", API)
print("-" * 100)
code, r = appel("GET", "/sante")
verifier("Santé : PostgreSQL, MongoDB, Redis et index uniques", code == 200, json.dumps({k: v for k, v in r.items() if k != "index_mongo"}))

# --- Validation, doublons, injection (PostgreSQL) --------------------------------
_, r = appel("POST", "/sites", [SITE])
verifier("Site valide inséré", r["inseres"] == 1, resume(r))
_, r = appel("POST", "/sites", [SITE])
verifier("Même site renvoyé : ignoré, pas de doublon", r["inseres"] == 0 and r["ignores"] == 1, resume(r))
_, r = appel("POST", "/sites", [dict(SITE, code="Test-98", pays="France")])
verifier("Site avec pays non autorisé : rejeté", r["rejetes"] == 1, r["rejets"][0]["regle"][:60])
code, r = appel("POST", "/sites", [dict(SITE, code="Test-97", **{"$where": "sleep(1000)"})])
verifier("Clé « $where » : requête entière refusée (400)", code == 400, r["detail"][:60])
_, r = appel("POST", "/cooperatives", [COOP, dict(COOP, code="COOP-98", site_code="Nulle-01")])
verifier("Coopérative : 1 valide, 1 site inconnu rejeté", r["inseres"] == 1 and r["rejetes"] == 1,
         resume(r) + " | " + r["rejets"][0]["regle"])
sans_consentement = {k: v for k, v in API_OK.items() if k != "consentement_le"}
sans_consentement.update(id="00000000-0000-4000-8000-000000000098", email="autre@example.org")
meme_email = dict(API_OK, id="00000000-0000-4000-8000-000000000097")
_, r = appel("POST", "/apiculteurs", [API_OK, meme_email, sans_consentement])
verifier("Apiculteur : e-mail déjà pris ignoré, sans consentement rejeté",
         r["inseres"] == 1 and r["ignores"] == 1 and r["rejetes"] == 1, resume(r))
mauvaise = dict(RUCHE, code="RU-9002", position={"type": "Point", "coordinates": [-14.9, 120]})
_, r = appel("POST", "/ruches", [RUCHE, mauvaise])
verifier("Ruche valide insérée (PostgreSQL + copie MongoDB), latitude 120 rejetée",
         r["inseres"] == 1 and r["rejetes"] == 1 and r["copie_mongo_hives"]["inseres"] == 1,
         resume(r) + f" | copie hives {r['copie_mongo_hives']}")

# --- Mesures (MongoDB + Redis) ----------------------------------------------------
lot = [mesure("2026-12-15T10:00:00Z"),
       mesure("2026-12-15T10:15:00Z"),
       mesure("2026-12-16T10:15:00Z", t=38.5, h=45.0, p=28.0),       # +24 h : surchauffe, air sec, -2 kg
       mesure("2026-12-15T10:00:00Z"),                                # doublon DANS le lot
       mesure("2026-12-15T10:30:00Z", h=120.0),                       # humidité impossible
       mesure("2026-12-15T10:45:00Z", ruche="RU-9999"),               # ruche inconnue
       dict(mesure("2026-12-15T11:00:00Z"), pression=1013)]           # champ non documenté
_, r = appel("POST", "/mesures", lot)
verifier("Lot de 7 mesures : 3 insérées, 1 doublon ignoré, 3 rejetées",
         (r["inseres"], r["ignores"], r["rejetes"]) == (3, 1, 3), resume(r))
for rej in r["rejets"]:
    print(f"       rejet n°{rej['index']} ({rej['cle'][:30]}) : {rej['regle'][:70]}")
_, r = appel("POST", "/mesures", lot)
verifier("Même lot renvoyé : 0 insérée (idempotence)", r["inseres"] == 0 and r["ignores"] == 4, resume(r))
_, r = appel("POST", "/mesures", [{"ruche_id": "RU-9001", "date": "2026-12-15T12:00:00Z",
                                    "temperature": 35, "humidite": 65, "poids_kg": 30}])
types = _docker("queenbee-mongodb", "mongosh", "queenbee", "--quiet", "--eval",
                "print(db.measures.countDocuments({ruche_id:'RU-9001', date:ISODate('2026-12-15T12:00:00Z'),"
                " temperature:{$type:'double'}, humidite:{$type:'double'}, poids_kg:{$type:'double'}}))")
verifier("Entiers envoyés (35, 65, 30) stockés en double", types == "1", f"documents dont les 3 champs sont double : {types}")

code, r = appel("GET", "/risques/Test-99")
top = r.get("classement", [{}])[0]
verifier("Risque Redis : RU-9001 score 50 (25 surchauffe + 5 sec + 20 poids)", top.get("score") == 50.0,
         f"{top} ttl={r.get('ttl_s')} s")
etat = _docker("queenbee-redis", "redis-cli", "HGETALL", "ruche:RU-9001").split("\n")
champs = dict(zip(etat[::2], etat[1::2]))
verifier("Redis ruche:RU-9001 sans position ni donnée personnelle", "position" not in champs and "apiculteur_id" not in champs
         and champs.get("variation_poids_24h") == "-2.0", " ".join(f"{k}={v}" for k, v in champs.items()))

# --- Inspection critique -> alerte pub/sub ---------------------------------------
abonne = subprocess.Popen(["docker", "exec", "queenbee-redis", "timeout", "4", "redis-cli", "SUBSCRIBE", "alertes:Test-99"],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
time.sleep(1.5)
insp = {"_id": "00000000-0000-4000-8000-0000000090a1", "ruche_id": "RU-9001", "date": "2026-12-16T11:00:00Z",
        "etat": "critique", "auteur_id": APIC, "version": 1,
        "observations": [{"type": "varroa", "niveau": 8}, {"type": "couvain", "etat": "absent"}]}
_, r = appel("POST", "/inspections", [insp, dict(insp, _id="00000000-0000-4000-8000-0000000090a2", etat="mauvais")])
verifier("Inspection critique insérée (1), état « mauvais » rejeté (1)", r["inseres"] == 1 and r["rejetes"] == 1,
         resume(r) + f" alertes={r['alertes_publiees']}")
recu = abonne.communicate(timeout=10)[0]
verifier("Alerte reçue par un abonné à alertes:Test-99", "inspection_critique" in recu,
         next((l for l in recu.splitlines() if "inspection_critique" in l), "rien reçu")[:80])
_, r = appel("POST", "/inspections", [insp])
verifier("Même inspection renvoyée (réseau coupé) : ignorée, pas de 2e alerte",
         r["inseres"] == 0 and r["ignores"] == 1 and r["alertes_publiees"] == 0, resume(r))

# --- Sécurité et traçabilité -----------------------------------------------------
sortie = _docker("-e", f"PGPASSWORD={ENV['API_DB_PASSWORD']}", "queenbee-postgres", "psql", "-h", "127.0.0.1",
                 "-U", "queenbee_api", "-d", "queenbee", "-c", "DELETE FROM site WHERE code = 'Test-99'")
verifier("Compte PostgreSQL de l'API : DELETE interdit", "permission denied" in sortie, sortie.splitlines()[0][:70])
rejets = _docker("queenbee-mongodb", "mongosh", "queenbee", "--quiet", "--eval",
                 "const r=db.rejets_ingestion.find({origine:'test'}).toArray();"
                 "print(r.length, JSON.stringify(Object.keys(r[0]||{})))")
verifier("Rejets tracés dans rejets_ingestion (clé + règle, sans contenu)", int(rejets.split()[0]) >= 8, rejets)

# --- Nettoyage final ---------------------------------------------------------------
print("-" * 100)
nettoyer()
print("Nettoyage : données de test supprimées (filtre origine = 'test')")
print(f"\n{sum(resultats)}/{len(resultats)} contrôles réussis")
print("TEST API REUSSI" if all(resultats) else "TEST API EN ECHEC")
sys.exit(0 if all(resultats) else 1)
