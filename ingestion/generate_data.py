"""
QueenBee - Étape 0 de l'ingestion : génération des données fictives dans data/
==============================================================================

Usage :   python ingestion/generate_data.py

Ce que fait le script (voir docs/gouvernance.pdf, §2) :
  - génère 7 fichiers dans data/ avec une GRAINE FIXE (2026) :
    le même lancement produit toujours exactement les mêmes fichiers ;
  - n'utilise que la bibliothèque standard de Python (rien à installer) ;
  - ne touche PAS aux fichiers d'exemple du professeur
    (hives.json, inspections.json, measures.json) ;
  - n'écrit dans AUCUNE base : l'envoi passe ensuite par l'API de contrôle ;
  - relit les fichiers écrits et vérifie : comptages, zéro doublon sur les
    clés uniques, références valides, valeurs dans les bornes de l'API.

Fichier               Format      Base cible                 Clé unique
cooperatives.json     JSON        PostgreSQL                 code
sites.json            JSON        PostgreSQL + PostGIS       code
apiculteurs.json      JSON        PostgreSQL                 id (UUID) + email
ruches.json           JSON        PostgreSQL + copie MongoDB code
recoltes.json         JSON        PostgreSQL                 (ruche_code, date_recolte)
inspections_generees.json JSON    MongoDB                    _id (UUID)
mesures.json          JSON        MongoDB                    (ruche_id, date)

Origine des données : générées aléatoirement. Les coordonnées des 8 sites sont
celles des vraies villes ; les personnes sont FICTIVES (e-mails en example.org,
numéros de téléphone volontairement invalides : indicatif suivi de « 00 »).
"""

import hashlib
import json
import math
import random
import sys
import unicodedata
import uuid
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

GRAINE = 2026
DATA = Path(__file__).resolve().parent.parent / "data"
NS = uuid.UUID("5b1e7c0a-2026-4b1e-9e00-000000000001")   # espace de noms des UUID déterministes

NB_RUCHES_PAR_SITE = 50                                  # 8 sites x 50 = 400 ruches
PREMIER_CODE_RUCHE = 2001                                # RU-2001 ... RU-2400 (RU-1xxx = J1-06)
APICULTEURS_PAR_COOP = 4                                 # 25 x 4 = 100 apiculteurs
MESURES_DEBUT = datetime(2026, 12, 14, tzinfo=timezone.utc)
MESURES_JOURS = 3
MESURES_PAS_MIN = 15                                     # une mesure toutes les 15 min = 96 / jour
INSPECTIONS_PAR_RUCHE = 3

# Sites : mêmes codes et centres que scripts/generate_measures.js (J1-06).
# centre = [longitude, latitude] des vraies villes (OpenStreetMap)
SITES = [
    ("Kolda-03",      "Kolda",      "Sénégal",       "+221", -14.95, 12.88, 4),
    ("Dakar-01",      "Dakar",      "Sénégal",       "+221", -17.45, 14.69, 3),
    ("Ziguinchor-01", "Ziguinchor", "Sénégal",       "+221", -16.27, 12.58, 3),
    ("Abidjan-02",    "Abidjan",    "Côte d'Ivoire", "+225",  -4.02,  5.35, 3),
    ("Bouake-01",     "Bouaké",     "Côte d'Ivoire", "+225",  -5.03,  7.69, 3),
    ("Douala-01",     "Douala",     "Cameroun",      "+237",   9.70,  4.05, 3),
    ("Yaounde-01",    "Yaoundé",    "Cameroun",      "+237",  11.52,  3.87, 3),
    ("Bafoussam-01",  "Bafoussam",  "Cameroun",      "+237",  10.42,  5.48, 3),
]   # dernier nombre : coopératives sur le site (total 25)

PRENOMS = {
    "Sénégal":       ["Moussa", "Awa", "Ibrahima", "Fatou", "Cheikh", "Aminata", "Ousmane", "Mariama",
                      "Abdoulaye", "Khady", "Mamadou", "Ndeye", "Lamine", "Seynabou"],
    "Côte d'Ivoire": ["Kouassi", "Aya", "Yao", "Adjoua", "Koffi", "Affoue", "Konan", "Amenan",
                      "Seydou", "Mariam", "Didier", "Akissi", "Bakary", "Salimata"],
    "Cameroun":      ["Jean", "Brigitte", "Paul", "Esther", "Samuel", "Clarisse", "Emmanuel", "Odette",
                      "Martin", "Chantal", "Hervé", "Solange", "Blaise", "Pauline"],
}
NOMS = {
    "Sénégal":       ["Diallo", "Ndiaye", "Sow", "Ba", "Fall", "Diop", "Sarr", "Faye", "Gueye", "Cisse"],
    "Côte d'Ivoire": ["Kouame", "Konan", "N'Guessan", "Kone", "Traore", "Ouattara", "Yao", "Bamba",
                      "Coulibaly", "Kouadio"],
    "Cameroun":      ["Mbarga", "Nkoulou", "Fotso", "Tchoumi", "Ngono", "Kamga", "Atangana", "Essomba",
                      "Nana", "Tagne"],
}
ESPECES = ["Apis mellifera adansonii"] * 8 + ["Apis mellifera"] * 2
TAGS = ["colline", "ombre", "soleil", "proche-eau", "foret", "plaine", "savane", "vent", "humide"]
TYPES_MIEL = {
    "Sénégal":       ["toutes fleurs", "mangrove", "anacardier", "acacia"],
    "Côte d'Ivoire": ["toutes fleurs", "manguier", "anacardier", "karité"],
    "Cameroun":      ["toutes fleurs", "forêt", "eucalyptus", "café"],
}
NOTES = [
    "Activite normale de la colonie.",
    "Colonie calme, bonne reserve de miel.",
    "Presence de frelons a surveiller.",
    "Couvain irregulier, a recontroler a la prochaine visite.",
    "Traces de fausse teigne sur un cadre.",
    "Forte activite de butinage.",
    "Reserve faible, prevoir un nourrissement.",
    "Ruche bruyante, possible orphelinage.",
]

rng = random.Random(GRAINE)


def uid(*parts):
    """UUID déterministe : même entrée -> même UUID (anti-doublon à la relance)."""
    return str(uuid.uuid5(NS, "/".join(str(p) for p in parts)))


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def ascii_min(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return "".join(c for c in s.lower() if c.isalnum())


def r1(x):
    return float(round(x, 1))   # toujours un float : évite le mélange int/double vu en J1-08


# --------------------------------------------------------------------------
# 1. Sites et coopératives
# --------------------------------------------------------------------------
sites, cooperatives = [], []
num_coop = 0
for code, ville, pays, _, lon, lat, nb_coop in SITES:
    sites.append({"code": code, "nom": ("Rucher d'" if ville[0] in "AEIOUY" else "Rucher de ") + ville, "ville": ville, "pays": pays,
                  "longitude": lon, "latitude": lat})
    for k in range(1, nb_coop + 1):
        num_coop += 1
        cooperatives.append({
            "code": f"COOP-{num_coop:02d}",
            "nom": f"Cooperative apicole de {ascii_min(ville).capitalize()} {k}",
            "site_code": code,
            "pays": pays,
            "date_creation": date(2012 + rng.randrange(12), rng.randint(1, 12), rng.randint(1, 28)).isoformat(),
        })

site_par_code = {s["code"]: s for s in sites}
prefixe_tel = {c[0]: c[3] for c in SITES}

# --------------------------------------------------------------------------
# 2. Apiculteurs (données PERSONNELLES fictives -> PostgreSQL uniquement)
# --------------------------------------------------------------------------
apiculteurs = []
emails = set()
for coop in cooperatives:
    pays = coop["pays"]
    for k in range(APICULTEURS_PAR_COOP):
        n = len(apiculteurs) + 1
        prenom, nom = rng.choice(PRENOMS[pays]), rng.choice(NOMS[pays])
        email = f"{ascii_min(prenom)}.{ascii_min(nom)}.{n:03d}@example.org"   # n garantit l'unicité
        emails.add(email)
        adhesion = date(2018 + rng.randrange(8), rng.randint(1, 12), rng.randint(1, 28))
        role = "coordinateur" if k == 0 else "apiculteur"
        if n == 1:
            role = "administrateur"
        elif n == 2:
            role = "gestionnaire"
        apiculteurs.append({
            "id": uid("apiculteur", n),
            "prenom": prenom,
            "nom": nom,
            "email": email,
            # indicatif réel + « 00 » : numéro volontairement inattribuable
            "telephone": f"{prefixe_tel[coop['site_code']]} 00 {rng.randint(100, 999)} {rng.randint(10, 99)} {rng.randint(10, 99)}",
            "role": role,
            "cooperative_code": coop["code"],
            "date_adhesion": adhesion.isoformat(),
            "consentement_le": iso(datetime(adhesion.year, adhesion.month, adhesion.day, 9, 0, tzinfo=timezone.utc)),
        })

apic_par_coop = {}
for a in apiculteurs:
    apic_par_coop.setdefault(a["cooperative_code"], []).append(a)

# --------------------------------------------------------------------------
# 3. Ruches (position GPS = donnée SENSIBLE)
# --------------------------------------------------------------------------
ruches = []
coops_par_site = {}
for c in cooperatives:
    coops_par_site.setdefault(c["site_code"], []).append(c)

num = PREMIER_CODE_RUCHE
for s in sites:
    coops = coops_par_site[s["code"]]
    for k in range(NB_RUCHES_PAR_SITE):
        coop = coops[k % len(coops)]
        # dispersion dans un rayon d'environ 5 km autour du centre du site
        dist_km, angle = 5 * math.sqrt(rng.random()), rng.uniform(0, 2 * math.pi)
        dlat = dist_km / 111.0 * math.sin(angle)
        dlon = dist_km / (111.0 * math.cos(math.radians(s["latitude"]))) * math.cos(angle)
        ruches.append({
            "code": f"RU-{num:04d}",
            "site": s["code"],
            "cooperative": coop["code"],
            "apiculteur_id": rng.choice(apic_par_coop[coop["code"]])["id"],
            "espece": rng.choice(ESPECES),
            "actif": True,
            "date_installation": date(2021 + rng.randrange(5), rng.randint(1, 12), rng.randint(1, 28)).isoformat(),
            "tags": sorted(rng.sample(TAGS, rng.randint(1, 3))),
            "position": {"type": "Point",
                         "coordinates": [round(s["longitude"] + dlon, 5), round(s["latitude"] + dlat, 5)]},
        })
        num += 1

# Ruches « à risque » (pour que Redis ait des alertes à calculer)
codes = [r["code"] for r in ruches]
surchauffe = set(rng.sample(codes, 12))                         # ~3 % : surchauffe le 3e jour
perte_poids = set(rng.sample([c for c in codes if c not in surchauffe], 8))   # ~2 % : perte de poids
pays_par_site = {s["code"]: s["pays"] for s in sites}

# --------------------------------------------------------------------------
# 4. Récoltes (1 à 3 par ruche en 2026, mois distincts -> clé unique garantie)
# --------------------------------------------------------------------------
recoltes = []
for r in ruches:
    mois = sorted(rng.sample([3, 4, 5, 6, 7, 11], rng.choice([1, 2, 2, 3])))
    for m in mois:
        recoltes.append({
            "ruche_code": r["code"],
            "date_recolte": date(2026, m, rng.randint(1, 28)).isoformat(),
            "quantite_kg": r1(rng.uniform(4, 22)),
            "type_miel": rng.choice(TYPES_MIEL[pays_par_site[r["site"]]]),
            "qualite": rng.choices(["A", "B", "C"], weights=[5, 4, 1])[0],
        })

# --------------------------------------------------------------------------
# 5. Inspections (3 par ruche : octobre, novembre, décembre 2026)
# --------------------------------------------------------------------------
inspections = []
for r in ruches:
    a_risque = r["code"] in surchauffe or r["code"] in perte_poids
    auteurs = apic_par_coop[r["cooperative"]]
    for k, (mois, jmax) in enumerate([(10, 31), (11, 30), (12, 13)][:INSPECTIONS_PAR_RUCHE]):
        derniere = k == INSPECTIONS_PAR_RUCHE - 1
        if derniere and a_risque:
            etat = rng.choice(["surveillance", "critique"])
        else:
            etat = rng.choices(["bon", "surveillance", "critique"], weights=[78, 18, 4])[0]
        niveau = {"bon": rng.randint(0, 2), "surveillance": rng.randint(3, 5), "critique": rng.randint(5, 8)}[etat]
        id_insp = uid("inspection", r["code"], k)
        couvain = {"bon": "compact", "surveillance": "irregulier", "critique": rng.choice(["irregulier", "absent"])}[etat]
        varroa = {"type": "varroa", "niveau": niveau}
        if niveau >= 3:
            varroa["photos"] = [f"insp_{id_insp[:8]}_{i:02d}.jpg" for i in range(1, rng.randint(2, 3))]
        obs = [{"type": "couvain", "etat": couvain}, varroa]
        if rng.random() < 0.6 or etat != "bon":
            obs.append({"type": "note", "texte": rng.choice(NOTES)})
        quand = datetime(2026, mois, rng.randint(1, jmax), rng.randint(7, 11), rng.choice([0, 15, 30, 45]),
                         tzinfo=timezone.utc)
        inspections.append({
            "_id": id_insp,
            "ruche_id": r["code"],
            "date": iso(quand),
            "etat": etat,
            "auteur_id": rng.choice(auteurs)["id"],   # UUID seul : pas de nom dans MongoDB
            "version": 1,
            "observations": obs,
        })

# --------------------------------------------------------------------------
# 6. Écriture des fichiers
# --------------------------------------------------------------------------
DATA.mkdir(exist_ok=True)


def ecrire_json(nom, docs):
    with open(DATA / nom, "w", encoding="utf-8", newline="\n") as f:
        json.dump(docs, f, ensure_ascii=False, indent=2)
        f.write("\n")


ecrire_json("cooperatives.json", cooperatives)
ecrire_json("sites.json", sites)
ecrire_json("apiculteurs.json", apiculteurs)
ecrire_json("ruches.json", ruches)
ecrire_json("recoltes.json", recoltes)
ecrire_json("inspections_generees.json", inspections)

# Mesures : tableau JSON écrit au fil de l'eau (115 200 documents, un par ligne pour limiter la taille),
# sans tout garder en mémoire
nb_pas = MESURES_JOURS * 24 * 60 // MESURES_PAS_MIN
with open(DATA / "mesures.json", "w", encoding="utf-8", newline="\n") as f:
    f.write("[\n")
    premiere = True
    for r in ruches:
        t0 = rng.uniform(34.0, 35.2)            # température de base du nid (°C)
        h0 = rng.uniform(56, 68)                # humidité de base (%)
        p = rng.uniform(18, 42)                 # poids de départ (kg)
        tendance = rng.uniform(0.03, 0.15) / 96 # prise de poids par pas (kg)
        if r["code"] in perte_poids:
            tendance = -rng.uniform(1.2, 2.0) / 96
        for k in range(nb_pas):
            quand = MESURES_DEBUT + timedelta(minutes=k * MESURES_PAS_MIN)
            heure = quand.hour + quand.minute / 60
            cycle = math.sin((heure - 8) / 24 * 2 * math.pi)   # max vers 14 h
            temp = t0 + 0.8 * cycle + rng.gauss(0, 0.2)
            hum = h0 - 6 * cycle + rng.gauss(0, 1.5)
            if r["code"] in surchauffe and k >= 2 * 96 + 40:      # 3e jour à partir de 10 h
                temp += min(4.5, (k - (2 * 96 + 40)) * 0.08)
                hum -= min(12, (k - (2 * 96 + 40)) * 0.2)
            p += tendance + rng.gauss(0, 0.03)
            butinage = -0.3 if 9 <= heure < 16 else 0.0       # abeilles sorties en journée
            f.write(("" if premiere else ",\n") + json.dumps({
                "ruche_id": r["code"],
                "date": iso(quand),
                "temperature": r1(temp),
                "humidite": r1(min(max(hum, 5), 98)),
                "poids_kg": r1(max(p + butinage, 1)),
            }, separators=(",", ":")))
            premiere = False
    f.write("\n]\n")

# --------------------------------------------------------------------------
# 7. Vérification : relecture des fichiers écrits
# --------------------------------------------------------------------------
erreurs = []


def lire_json(nom):
    with open(DATA / nom, encoding="utf-8") as f:
        return json.load(f)


def doublons(nom, valeurs):
    n = sum(c - 1 for c in Counter(valeurs).values() if c > 1)
    if n:
        erreurs.append(f"{nom} : {n} doublon(s)")
    return n


def refs(nom, valeurs, connues):
    n = sum(1 for v in valeurs if v not in connues)
    if n:
        erreurs.append(f"{nom} : {n} référence(s) cassée(s)")
    return n


def iso_ok(s):
    try:
        datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")
        return True
    except (TypeError, ValueError):
        return False


f_coop, f_site, f_api, f_ruche, f_rec = (lire_json(n) for n in
                                         ("cooperatives.json", "sites.json", "apiculteurs.json", "ruches.json", "recoltes.json"))
f_insp, f_mes = lire_json("inspections_generees.json"), lire_json("mesures.json")

codes_site = {s["code"] for s in f_site}
codes_coop = {c["code"] for c in f_coop}
ids_api = {a["id"] for a in f_api}
codes_ruche = {r["code"] for r in f_ruche}

lignes = []   # (fichier, volume, doublons, références cassées)
lignes.append(("cooperatives.json", len(f_coop), doublons("cooperatives", [c["code"] for c in f_coop]),
               refs("cooperatives.site_code", [c["site_code"] for c in f_coop], codes_site)))
lignes.append(("sites.json", len(f_site), doublons("sites", [s["code"] for s in f_site]), 0))
lignes.append(("apiculteurs.json", len(f_api),
               doublons("apiculteurs.id", [a["id"] for a in f_api]) + doublons("apiculteurs.email", [a["email"] for a in f_api]),
               refs("apiculteurs.cooperative_code", [a["cooperative_code"] for a in f_api], codes_coop)))
lignes.append(("ruches.json", len(f_ruche), doublons("ruches", [r["code"] for r in f_ruche]),
               refs("ruches.site", [r["site"] for r in f_ruche], codes_site)
               + refs("ruches.cooperative", [r["cooperative"] for r in f_ruche], codes_coop)
               + refs("ruches.apiculteur_id", [r["apiculteur_id"] for r in f_ruche], ids_api)))
lignes.append(("recoltes.json", len(f_rec), doublons("recoltes", [(r["ruche_code"], r["date_recolte"]) for r in f_rec]),
               refs("recoltes.ruche_code", [r["ruche_code"] for r in f_rec], codes_ruche)))
lignes.append(("inspections_generees.json", len(f_insp), doublons("inspections", [i["_id"] for i in f_insp]),
               refs("inspections.ruche_id", [i["ruche_id"] for i in f_insp], codes_ruche)
               + refs("inspections.auteur_id", [i["auteur_id"] for i in f_insp], ids_api)))
lignes.append(("mesures.json", len(f_mes), doublons("mesures", [(m["ruche_id"], m["date"]) for m in f_mes]),
               refs("mesures.ruche_id", [m["ruche_id"] for m in f_mes], codes_ruche)))

# mêmes règles que l'API de contrôle (gouvernance §3)
hors_bornes = sum(1 for m in f_mes if not (0 <= m["humidite"] <= 100 and m["poids_kg"] > 0 and -10 <= m["temperature"] <= 70))
pas_float = sum(1 for m in f_mes for c in ("temperature", "humidite", "poids_kg") if not isinstance(m[c], float))
etat_ko = sum(1 for i in f_insp if i["etat"] not in ("bon", "surveillance", "critique"))
dates_ko = sum(1 for d in f_insp + f_mes if not iso_ok(d["date"]))
dollar = sum(1 for l in open(DATA / "inspections_generees.json", encoding="utf-8") if '"$' in l)
for nom, n in [("mesures hors bornes", hors_bornes), ("mesures non float", pas_float),
               ("inspections : etat invalide", etat_ko), ("dates non ISO 8601", dates_ko),
               ("clés commençant par $", dollar)]:
    if n:
        erreurs.append(f"{nom} : {n}")

attendu = {"cooperatives.json": 25, "sites.json": 8, "apiculteurs.json": 100, "ruches.json": 400,
           "inspections_generees.json": 400 * INSPECTIONS_PAR_RUCHE, "mesures.json": 400 * nb_pas}
for fichier, vol, _, _ in lignes:
    if fichier in attendu and vol != attendu[fichier]:
        erreurs.append(f"{fichier} : {vol} au lieu de {attendu[fichier]}")

# --------------------------------------------------------------------------
# 8. Rapport
# --------------------------------------------------------------------------
print(f"Génération QueenBee (graine {GRAINE}) -> {DATA}")
print()
print(f"{'Fichier':<27}{'Lignes':>9}{'Doublons':>10}{'Réf. cassées':>14}{'Taille':>11}   Empreinte SHA-256")
print("-" * 95)
for fichier, vol, dbl, ref in lignes:
    chemin = DATA / fichier
    taille = chemin.stat().st_size
    t = f"{taille / 1e6:.1f} Mo" if taille >= 1e6 else f"{taille / 1e3:.1f} ko"
    empreinte = hashlib.sha256(chemin.read_bytes()).hexdigest()[:16]
    print(f"{fichier:<27}{vol:>9,}{dbl:>10}{ref:>14}{t:>11}   {empreinte}".replace(",", " "))
print("-" * 95)
print(f"Mesures du {iso(MESURES_DEBUT)} au {iso(MESURES_DEBUT + timedelta(minutes=(nb_pas - 1) * MESURES_PAS_MIN))}"
      f" ({MESURES_JOURS} j x {24 * 60 // MESURES_PAS_MIN} mesures x 400 ruches)")
print(f"Ruches à risque prévues : {len(surchauffe)} en surchauffe, {len(perte_poids)} en perte de poids")
print(f"États des inspections : {dict(sorted(Counter(i['etat'] for i in f_insp).items()))}")
print(f"Contrôles API : {hors_bornes} hors bornes, {pas_float} non float, {etat_ko} état invalide, "
      f"{dates_ko} date non ISO, {dollar} clé '$'")
print()
if erreurs:
    print("GENERATION EN ECHEC :")
    for e in erreurs:
        print("  -", e)
    sys.exit(1)
print("GENERATION REUSSIE : 0 doublon, 0 référence cassée, toutes les valeurs passent les contrôles de l'API")
