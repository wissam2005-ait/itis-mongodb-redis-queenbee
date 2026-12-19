"""
QueenBee - API de contrôle de l'ingestion (docs/gouvernance.pdf, §3 et §4)
==========================================================================

Aucun script n'écrit directement dans une base : tout passe par ici.
Pour chaque lot reçu, l'API :
  1. refuse toute la requête si une clé commence par « $ » (anti-injection) ;
  2. valide chaque donnée (modeles.py) : sinon -> rejet, noté dans rejets_ingestion ;
  3. vérifie que les références existent (site, coopérative, ruche, apiculteur) ;
  4. insère SANS DOUBLON : PostgreSQL « ON CONFLICT DO NOTHING »,
     MongoDB upsert « $setOnInsert » ; des clés uniques en base en sont la garantie ;
  5. met à jour Redis (dernier état, classement des risques, alertes).
Chaque route renvoie { lus, inseres, ignores, rejetes, rejets[:20] }.

Routes                          Base
POST /sites, /cooperatives,     PostgreSQL
     /apiculteurs, /recoltes
POST /ruches                    PostgreSQL + copie MongoDB « hives »
POST /inspections               MongoDB « inspections » (+ alerte Redis si critique)
POST /mesures                   MongoDB « measures » (+ ruche:<code>, risque:<site>)
POST /admin/redis/reconstruire  Redis, recalculé depuis MongoDB
GET  /risques/{site}            Redis (lecture du classement)
GET  /sante                     les trois bases
"""

import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

import redis
from fastapi import Body, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from psycopg_pool import ConnectionPool
from pydantic import ValidationError
from pymongo import MongoClient, UpdateOne
from pymongo.errors import BulkWriteError, OperationFailure

from .modeles import Apiculteur, Cooperative, Inspection, Mesure, Modele, Recolte, Ruche, Site

PG_DSN = os.environ["PG_DSN"]
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://mongodb:27017")
MONGO_DB = os.environ.get("MONGO_DB", "queenbee")
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")

TAILLE_MAX_LOT = 5000
ORIGINES = {"api", "import", "test"}
TTL_MESURES = 34_128_000      # 13 mois  (gouvernance §5)
TTL_REJETS = 7_776_000        # 90 jours
TTL_ETAT = 86_400             # ruche:<code>   24 h
TTL_RISQUE = 3_600            # risque:<site>  1 h

log = logging.getLogger("uvicorn.error")
ctx: dict[str, Any] = {}


# ---------------------------------------------------------------------------
# Démarrage : connexions + index uniques MongoDB (garantie anti-doublon)
# ---------------------------------------------------------------------------
def creer_index(db) -> dict[str, str]:
    specs = [
        ("hives", [("code", 1)], {"unique": True, "name": "code_unique"}),
        ("measures", [("ruche_id", 1), ("date", 1)], {"unique": True, "name": "ruche_date_unique"}),
        ("measures", [("date", 1)], {"expireAfterSeconds": TTL_MESURES, "name": "ttl_13_mois"}),
        ("rejets_ingestion", [("date", 1)], {"expireAfterSeconds": TTL_REJETS, "name": "ttl_90_jours"}),
    ]
    etat = {}
    for coll, cles, opts in specs:
        try:
            db[coll].create_index(cles, **opts)
            etat[f"{coll}.{opts['name']}"] = "ok"
        except OperationFailure as e:
            etat[f"{coll}.{opts['name']}"] = f"ERREUR : {e.details.get('errmsg', e)}"
            log.error("index %s.%s : %s", coll, opts["name"], e)
    return etat


@asynccontextmanager
async def lifespan(app: FastAPI):
    ctx["pg"] = ConnectionPool(PG_DSN, min_size=1, max_size=5, open=True)
    ctx["mongo"] = MongoClient(MONGO_URI, tz_aware=True)
    ctx["db"] = ctx["mongo"][MONGO_DB]
    ctx["r"] = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    ctx["index"] = creer_index(ctx["db"])
    yield
    ctx["pg"].close()
    ctx["mongo"].close()


app = FastAPI(title="QueenBee - API de contrôle", version="1.0", lifespan=lifespan)


# ---------------------------------------------------------------------------
# Outils communs
# ---------------------------------------------------------------------------
def maintenant() -> datetime:
    return datetime.now(timezone.utc)


def iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cle_interdite(obj: Any, chemin: str = "") -> str | None:
    """Renvoie le chemin de la première clé qui commence par « $ » (opérateur MongoDB caché)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).startswith("$"):
                return chemin + str(k)
            trouve = cle_interdite(v, f"{chemin}{k}.")
            if trouve:
                return trouve
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            trouve = cle_interdite(v, f"{chemin}{i}.")
            if trouve:
                return trouve
    return None


def verifier_origine(origine: str) -> str:
    if origine not in ORIGINES:
        raise HTTPException(400, f"en-tête X-Origine invalide : {origine!r} (attendu : {sorted(ORIGINES)})")
    return origine


def identifiant(brut: Any, modele: type[Modele]) -> str:
    if not isinstance(brut, dict):
        return "?"
    return "/".join(str(brut.get(c, "?")) for c in modele.CLE)


def valider(lot: list[Any], modele: type[Modele]):
    """Étapes 1 et 2 : anti-injection sur tout le lot, puis validation donnée par donnée."""
    if len(lot) > TAILLE_MAX_LOT:
        raise HTTPException(413, f"lot trop gros : {len(lot)} > {TAILLE_MAX_LOT}")
    interdite = cle_interdite(lot)
    if interdite:
        raise HTTPException(400, f"requête refusée : clé interdite (commence par $) : {interdite}")
    valides, rejets = [], []
    for i, brut in enumerate(lot):
        try:
            valides.append((i, modele.model_validate(brut)))
        except ValidationError as e:
            err = e.errors()[0]
            champ = ".".join(str(x) for x in err["loc"]) or "document"
            rejets.append({"index": i, "cle": identifiant(brut, modele), "regle": f"{champ} : {err['msg']}"})
    return valides, rejets


def rejeter(rejets: list, i: int, cle: str, regle: str):
    rejets.append({"index": i, "cle": cle, "regle": regle})


def journaliser(route: str, origine: str, rejets: list):
    """Trace des rejets (TTL 90 jours). Jamais de contenu sensible : seulement la clé et la règle."""
    if rejets:
        quand = maintenant()
        ctx["db"].rejets_ingestion.insert_many(
            [{"date": quand, "route": route, "origine": origine, **r} for r in rejets])


def bilan(route, origine, lus, inseres, ignores, rejets, **extra):
    rejets.sort(key=lambda r: r["index"])
    journaliser(route, origine, rejets)
    return {"route": route, "lus": lus, "inseres": inseres, "ignores": ignores,
            "rejetes": len(rejets), "rejets": rejets[:20], **extra}


def existants(cur, table: str, colonne: str, valeurs) -> set[str]:
    """Valeurs de « colonne » déjà présentes dans « table » (vérification des références)."""
    valeurs = sorted({str(v) for v in valeurs if v is not None})
    if not valeurs:
        return set()
    cur.execute(f"SELECT {colonne}::text FROM {table} WHERE {colonne}::text = ANY(%s)", (valeurs,))
    return {ligne[0] for ligne in cur.fetchall()}


def inserer_pg(route, origine, lot, modele, sql, refs, ligne_sql):
    """Route PostgreSQL générique : validation, références, INSERT ... ON CONFLICT DO NOTHING."""
    origine = verifier_origine(origine)
    valides, rejets = valider(lot, modele)
    inseres = 0
    with ctx["pg"].connection() as conn, conn.cursor() as cur:
        connus = {champ: existants(cur, table, col, [getattr(m, champ) for _, m in valides])
                  for champ, (table, col) in refs.items()}
        a_inserer = []
        for i, m in valides:
            manquant = next((c for c in refs if getattr(m, c) is not None and str(getattr(m, c)) not in connus[c]), None)
            if manquant:
                rejeter(rejets, i, identifiant(m.model_dump(mode="json", by_alias=True), modele),
                        f"{manquant} : référence inconnue ({getattr(m, manquant)})")
            else:
                a_inserer.append((i, m))
        for _, m in a_inserer:
            cur.execute(sql, ligne_sql(m) + (origine,))
            inseres += cur.rowcount       # 0 si la ligne existait déjà (ON CONFLICT DO NOTHING)
    return valides, a_inserer, bilan(route, origine, len(lot), inseres, len(a_inserer) - inseres, rejets)


# ---------------------------------------------------------------------------
# Redis : dernier état et score de risque d'une ruche
# ---------------------------------------------------------------------------
def score_risque(t: float, h: float, dp: float | None) -> float:
    """0 = normal. Surchauffe au-dessus de 36 °C, air sec sous 50 %, perte de poids > 0,5 kg/24 h."""
    s = 0.0
    if t > 36:
        s += (t - 36) * 10
    if h < 50:
        s += 50 - h
    if dp is not None and dp < -0.5:
        s += -dp * 10
    return round(s, 1)


def maj_etat_ruche(code: str, site: str, m: dict, forcer: bool = False) -> bool:
    """ruche:<code> (hachage, 24 h) et risque:<site> (ensemble trié, 1 h).
    Aucune donnée personnelle ni position GPS dans Redis (gouvernance §4)."""
    r, db = ctx["r"], ctx["db"]
    cle = f"ruche:{code}"
    actuelle = r.hget(cle, "date")
    if not forcer and actuelle and actuelle >= iso(m["date"]):
        return False                   # Redis connaît déjà une mesure plus récente
    avant = db.measures.find_one({"ruche_id": code, "date": {"$lte": m["date"] - timedelta(hours=24)}},
                                 sort=[("date", -1)], projection={"_id": 0, "poids_kg": 1})
    dp = round(m["poids_kg"] - avant["poids_kg"], 1) if avant else None
    s = score_risque(m["temperature"], m["humidite"], dp)
    p = r.pipeline()
    p.hset(cle, mapping={"site": site, "date": iso(m["date"]), "temperature": m["temperature"],
                         "humidite": m["humidite"], "poids_kg": m["poids_kg"],
                         "variation_poids_24h": "" if dp is None else dp, "score_risque": s})
    p.expire(cle, TTL_ETAT)
    p.zadd(f"risque:{site}", {code: s})
    p.expire(f"risque:{site}", TTL_RISQUE)
    p.execute()
    return True


def sites_des_ruches(codes) -> dict[str, str]:
    codes = sorted(set(codes))
    if not codes:
        return {}
    with ctx["pg"].connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT code, site_code FROM ruche WHERE code = ANY(%s)", (codes,))
        return dict(cur.fetchall())


def upsert_mongo(coll, ops) -> tuple[int, dict[int, Any]]:
    """bulk_write non ordonné d'upserts ; un E11000 (doublon arrêté par l'index unique) compte comme ignoré."""
    if not ops:
        return 0, {}
    try:
        res = coll.bulk_write(ops, ordered=False)
        return res.upserted_count, res.upserted_ids
    except BulkWriteError as e:
        autres = [w for w in e.details["writeErrors"] if w["code"] != 11000]
        if autres:
            raise
        ids = {u["index"]: u["_id"] for u in e.details.get("upserted", [])}
        return len(ids), ids


# ---------------------------------------------------------------------------
# Routes PostgreSQL
# ---------------------------------------------------------------------------
@app.post("/sites")
def post_sites(lot: list[Any] = Body(...), x_origine: str = Header("api")):
    sql = ("INSERT INTO site (code, nom, ville, pays, position, origine) VALUES "
           "(%s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s) ON CONFLICT DO NOTHING")
    return inserer_pg("/sites", x_origine, lot, Site, sql, {},
                      lambda m: (m.code, m.nom, m.ville, m.pays, m.longitude, m.latitude))[2]


@app.post("/cooperatives")
def post_cooperatives(lot: list[Any] = Body(...), x_origine: str = Header("api")):
    sql = ("INSERT INTO cooperative (code, nom, site_code, pays, date_creation, origine) "
           "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING")
    return inserer_pg("/cooperatives", x_origine, lot, Cooperative, sql, {"site_code": ("site", "code")},
                      lambda m: (m.code, m.nom, m.site_code, m.pays, m.date_creation))[2]


@app.post("/apiculteurs")
def post_apiculteurs(lot: list[Any] = Body(...), x_origine: str = Header("api")):
    sql = ("INSERT INTO apiculteur (id, prenom, nom, email, telephone, role, cooperative_code, "
           "date_adhesion, consentement_le, origine) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
           "ON CONFLICT DO NOTHING")      # id ET email uniques : l'un ou l'autre déjà vu -> ignoré
    return inserer_pg("/apiculteurs", x_origine, lot, Apiculteur, sql,
                      {"cooperative_code": ("cooperative", "code")},
                      lambda m: (m.id, m.prenom, m.nom, m.email, m.telephone, m.role, m.cooperative_code,
                                 m.date_adhesion, m.consentement_le))[2]


@app.post("/ruches")
def post_ruches(lot: list[Any] = Body(...), x_origine: str = Header("api")):
    sql = ("INSERT INTO ruche (code, site_code, cooperative_code, apiculteur_id, espece, actif, "
           "date_installation, tags, position, origine) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, "
           "ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s) ON CONFLICT DO NOTHING")
    _, acceptees, rapport = inserer_pg(
        "/ruches", x_origine, lot, Ruche, sql,
        {"site": ("site", "code"), "cooperative": ("cooperative", "code"), "apiculteur_id": ("apiculteur", "id")},
        lambda m: (m.code, m.site, m.cooperative, m.apiculteur_id, m.espece, m.actif, m.date_installation,
                   m.tags, m.position.coordinates[0], m.position.coordinates[1]))
    # Copie dans MongoDB « hives » (lecture rapide, index 2dsphere) : sans apiculteur
    quand = maintenant()
    ops = [UpdateOne({"code": m.code}, {"$setOnInsert": {
        "site": m.site, "cooperative": m.cooperative, "espece": m.espece, "actif": m.actif, "tags": m.tags,
        "position": {"type": "Point", "coordinates": list(m.position.coordinates)},
        "origine": x_origine, "cree_le": quand}}, upsert=True) for _, m in acceptees]   # déjà vérifiée
    n, _ = upsert_mongo(ctx["db"].hives, ops)
    rapport["copie_mongo_hives"] = {"inseres": n, "ignores": len(ops) - n}
    return rapport


@app.post("/recoltes")
def post_recoltes(lot: list[Any] = Body(...), x_origine: str = Header("api")):
    sql = ("INSERT INTO recolte (ruche_code, date_recolte, quantite_kg, type_miel, qualite, origine) "
           "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING")
    return inserer_pg("/recoltes", x_origine, lot, Recolte, sql, {"ruche_code": ("ruche", "code")},
                      lambda m: (m.ruche_code, m.date_recolte, m.quantite_kg, m.type_miel, m.qualite))[2]


# ---------------------------------------------------------------------------
# Routes MongoDB (+ Redis)
# ---------------------------------------------------------------------------
def refs_mongo(valides, rejets, modele, verifs):
    """Références vérifiées dans le référentiel PostgreSQL (source de vérité)."""
    with ctx["pg"].connection() as conn, conn.cursor() as cur:
        connus = {champ: existants(cur, table, col, [getattr(m, champ) for _, m in valides])
                  for champ, (table, col) in verifs.items()}
    ok = []
    for i, m in valides:
        manquant = next((c for c in verifs if str(getattr(m, c)) not in connus[c]), None)
        if manquant:
            rejeter(rejets, i, identifiant(m.model_dump(mode="json", by_alias=True), modele),
                    f"{manquant} : référence inconnue ({getattr(m, manquant)})")
        else:
            ok.append((i, m))
    return ok


@app.post("/inspections")
def post_inspections(lot: list[Any] = Body(...), x_origine: str = Header("api")):
    origine = verifier_origine(x_origine)
    valides, rejets = valider(lot, Inspection)
    ok = refs_mongo(valides, rejets, Inspection, {"ruche_id": ("ruche", "code"), "auteur_id": ("apiculteur", "id")})
    quand = maintenant()
    ops = [UpdateOne({"_id": str(m.id)}, {"$setOnInsert": {
        "ruche_id": m.ruche_id, "date": m.date, "etat": m.etat, "auteur_id": str(m.auteur_id),
        "version": m.version, "observations": [o.model_dump(exclude_none=True) for o in m.observations],
        "origine": origine, "cree_le": quand}}, upsert=True) for _, m in ok]
    n, nouveaux = upsert_mongo(ctx["db"].inspections, ops)

    # Redis : seules les inspections NOUVELLES déclenchent alerte et invalidation du cache
    sites = sites_des_ruches(m.ruche_id for _, m in ok)
    alertes, sites_touches = 0, set()
    p = ctx["r"].pipeline()
    for k in nouveaux:
        m = ok[k][1]
        site = sites[m.ruche_id]
        sites_touches.add(site)
        if m.etat == "critique":
            p.publish(f"alertes:{site}", json.dumps({"type": "inspection_critique", "ruche": m.ruche_id,
                                                     "inspection": str(m.id), "date": iso(m.date)}))
            alertes += 1
    for site in sites_touches:
        p.delete(f"synthese:{site}")
    p.execute()
    return bilan("/inspections", origine, len(lot), n, len(ok) - n, rejets, alertes_publiees=alertes)


@app.post("/mesures")
def post_mesures(lot: list[Any] = Body(...), x_origine: str = Header("api")):
    origine = verifier_origine(x_origine)
    valides, rejets = valider(lot, Mesure)
    ok = refs_mongo(valides, rejets, Mesure, {"ruche_id": ("ruche", "code")})
    quand = maintenant()
    ops = [UpdateOne({"ruche_id": m.ruche_id, "date": m.date}, {"$setOnInsert": {
        "temperature": m.temperature, "humidite": m.humidite, "poids_kg": m.poids_kg,
        "origine": origine, "cree_le": quand}}, upsert=True) for _, m in ok]
    n, nouveaux = upsert_mongo(ctx["db"].measures, ops)

    # Redis : dernier état de chaque ruche touchée par une mesure NOUVELLE
    derniere: dict[str, Mesure] = {}
    for k in nouveaux:
        m = ok[k][1]
        if m.ruche_id not in derniere or m.date > derniere[m.ruche_id].date:
            derniere[m.ruche_id] = m
    sites = sites_des_ruches(derniere)
    maj = sum(maj_etat_ruche(code, sites[code], m.model_dump()) for code, m in derniere.items())
    return bilan("/mesures", origine, len(lot), n, len(ok) - n, rejets, etats_redis_mis_a_jour=maj)


# ---------------------------------------------------------------------------
# Redis : reconstruction et lecture
# ---------------------------------------------------------------------------
@app.post("/admin/redis/reconstruire")
def reconstruire_redis():
    """Redis n'est jamais la source de vérité : on efface ses clés calculées et on les recalcule depuis MongoDB."""
    r, db = ctx["r"], ctx["db"]
    effacees = 0
    for motif in ("ruche:*", "risque:*", "synthese:*"):
        lot = list(r.scan_iter(match=motif, count=500))
        for i in range(0, len(lot), 500):
            effacees += r.delete(*lot[i:i + 500])
    with ctx["pg"].connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT code, site_code FROM ruche ORDER BY code")
        ruches = cur.fetchall()
    calculees = 0
    for code, site in ruches:
        m = db.measures.find_one({"ruche_id": code}, sort=[("date", -1)],
                                 projection={"_id": 0, "date": 1, "temperature": 1, "humidite": 1, "poids_kg": 1})
        if m:
            calculees += maj_etat_ruche(code, site, m, forcer=True)
    sites = sorted({s for _, s in ruches})
    return {"cles_effacees": effacees, "ruches_referentiel": len(ruches), "etats_calcules": calculees,
            "sites": len(sites), "top_risques": top_risques(sites, 5)}


def top_risques(sites, n):
    tous = []
    for s in sites:
        tous += [(score, code, s) for code, score in ctx["r"].zrevrange(f"risque:{s}", 0, n - 1, withscores=True)]
    return [{"ruche": c, "site": s, "score": sc} for sc, c, s in sorted(tous, reverse=True)[:n]]


@app.get("/risques/{site}")
def get_risques(site: str, n: int = 10):
    classement = ctx["r"].zrevrange(f"risque:{site}", 0, n - 1, withscores=True)
    if not classement:
        raise HTTPException(404, f"aucun classement pour le site {site} (expiré ou jamais calculé)")
    return {"site": site, "ttl_s": ctx["r"].ttl(f"risque:{site}"),
            "classement": [{"ruche": c, "score": s} for c, s in classement]}


@app.get("/stats")
def stats():
    """Comptages en lecture seule, pour vérifier l'ingestion (total et part venue des imports)."""
    res = {"postgres": {}, "mongodb": {}, "redis": {}, "doublons": {}}
    with ctx["pg"].connection() as conn, conn.cursor() as cur:
        for table in ("site", "cooperative", "apiculteur", "ruche", "recolte"):
            cur.execute(f"SELECT count(*), count(*) FILTER (WHERE origine = 'import') FROM {table}")
            total, importes = cur.fetchone()
            res["postgres"][table] = {"total": total, "import": importes}
    db = ctx["db"]
    for coll in ("hives", "inspections", "measures"):
        res["mongodb"][coll] = {"total": db[coll].estimated_document_count(),
                                "import": db[coll].count_documents({"origine": "import"})}
    # Contrôle indépendant des index : groupes (ruche_id, date) présents plus d'une fois
    res["doublons"]["measures (ruche_id, date)"] = len(list(db.measures.aggregate([
        {"$group": {"_id": {"r": "$ruche_id", "d": "$date"}, "n": {"$sum": 1}}},
        {"$match": {"n": {"$gt": 1}}}], allowDiskUse=True)))
    res["doublons"]["hives (code)"] = len(list(db.hives.aggregate([
        {"$group": {"_id": "$code", "n": {"$sum": 1}}}, {"$match": {"n": {"$gt": 1}}}])))
    for motif in ("ruche:*", "risque:*", "synthese:*"):
        res["redis"][motif] = sum(1 for _ in ctx["r"].scan_iter(match=motif, count=1000))
    return res


@app.get("/sante")
def sante():
    etat = {}
    try:
        with ctx["pg"].connection() as conn:
            conn.execute("SELECT 1")
        etat["postgres"] = "ok"
    except Exception as e:      # noqa: BLE001 - on rapporte l'erreur telle quelle
        etat["postgres"] = f"ERREUR : {e}"
    try:
        ctx["db"].command("ping")
        etat["mongodb"] = "ok"
    except Exception as e:      # noqa: BLE001
        etat["mongodb"] = f"ERREUR : {e}"
    try:
        ctx["r"].ping()
        etat["redis"] = "ok"
    except Exception as e:      # noqa: BLE001
        etat["redis"] = f"ERREUR : {e}"
    etat["index_mongo"] = ctx["index"]
    tout_ok = all(v == "ok" for k, v in etat.items() if k != "index_mongo") and \
        all(v == "ok" for v in ctx["index"].values())
    return JSONResponse(etat, status_code=200 if tout_ok else 503)
