"""
Outils communs aux scripts d'import QueenBee.

Les scripts n'ont AUCUN accès direct aux bases : ils lisent data/ et envoient
les données à l'API de contrôle, par lots, avec l'en-tête « X-Origine: import ».
Bibliothèque standard uniquement (aucune dépendance à installer).

Variables d'environnement :
  API_URL     adresse de l'API      (défaut http://127.0.0.1:8000 ; http://api:8000 dans Docker)
  DATA_DIR    dossier des fichiers  (défaut <dépôt>/data ; /data dans Docker)
  TAILLE_LOT  données par requête   (défaut 1000)
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000").rstrip("/")
DATA = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
TAILLE_LOT = int(os.environ.get("TAILLE_LOT", "1000"))


class ErreurAPI(Exception):
    pass


def requete(methode: str, route: str, corps=None, essais: int = 4):
    """Appel HTTP avec reprise si l'API est momentanément injoignable (pas si elle refuse la donnée)."""
    donnees = None if corps is None else json.dumps(corps, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(API_URL + route, data=donnees, method=methode,
                                 headers={"Content-Type": "application/json", "X-Origine": "import"})
    for essai in range(1, essais + 1):
        try:
            with urllib.request.urlopen(req, timeout=120) as rep:
                return json.loads(rep.read())
        except urllib.error.HTTPError as e:            # l'API a répondu : pas de nouvel essai
            raise ErreurAPI(f"{methode} {route} -> HTTP {e.code} : {e.read().decode('utf-8', 'replace')[:300]}")
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            if essai == essais:
                raise ErreurAPI(f"{methode} {route} : API injoignable ({e})")
            time.sleep(2 * essai)


def attendre_api(delai_max: int = 120):
    debut = time.time()
    while True:
        try:
            etat = requete("GET", "/sante", essais=1)
            if all(etat.get(b) == "ok" for b in ("postgres", "mongodb", "redis")):
                return etat
        except ErreurAPI:
            pass
        if time.time() - debut > delai_max:
            sys.exit(f"API non prête après {delai_max} s ({API_URL}/sante)")
        time.sleep(2)


def lire_json(nom: str) -> list[dict]:
    with open(DATA / nom, encoding="utf-8") as f:
        return json.load(f)


def par_lots(docs, taille: int = TAILLE_LOT):
    lot = []
    for d in docs:
        lot.append(d)
        if len(lot) == taille:
            yield lot
            lot = []
    if lot:
        yield lot


class Rapport:
    """Cumule les réponses de l'API et affiche le bilan : lus, insérés, ignorés (doublons), rejetés."""

    def __init__(self, titre: str):
        self.titre, self.lignes, self.rejets = titre, [], []
        print(f"{titre}  ->  API {API_URL}  (lots de {TAILLE_LOT})")

    def envoyer(self, fichier: str, route: str, docs) -> dict:
        debut = time.time()
        total = {"lus": 0, "inseres": 0, "ignores": 0, "rejetes": 0, "requetes": 0}
        for lot in par_lots(docs):
            rep = requete("POST", route, lot)
            for k in ("lus", "inseres", "ignores", "rejetes"):
                total[k] += rep[k]
            total["requetes"] += 1
            decalage = (total["requetes"] - 1) * TAILLE_LOT
            self.rejets += [dict(r, fichier=fichier, ligne=decalage + r["index"] + 1) for r in rep["rejets"]]
            if total["requetes"] % 20 == 0:
                print(f"   ... {fichier} : {total['lus']:,} lus".replace(",", " "), flush=True)
        total["duree"] = time.time() - debut
        self.lignes.append((fichier, route, total))
        return total

    def afficher(self) -> dict:
        print()
        print(f"{'Fichier':<27}{'Route API':<15}{'Lus':>9}{'Insérés':>10}{'Ignorés':>10}{'Rejetés':>10}{'Requêtes':>10}{'Durée':>9}")
        print("-" * 100)
        somme = {"lus": 0, "inseres": 0, "ignores": 0, "rejetes": 0}
        for fichier, route, t in self.lignes:
            print(f"{fichier:<27}{route:<15}{t['lus']:>9,}{t['inseres']:>10,}{t['ignores']:>10,}{t['rejetes']:>10,}"
                  f"{t['requetes']:>10}{t['duree']:>8.1f}s".replace(",", " "))
            for k in somme:
                somme[k] += t[k]
        print("-" * 100)
        print(f"{'TOTAL':<42}{somme['lus']:>9,}{somme['inseres']:>10,}{somme['ignores']:>10,}{somme['rejetes']:>10,}".replace(",", " "))
        for r in self.rejets[:10]:
            print(f"   rejet {r['fichier']} ligne {r['ligne']} ({r['cle']}) : {r['regle']}")
        if len(self.rejets) > 10:
            print(f"   ... et {len(self.rejets) - 10} autres rejets (collection rejets_ingestion)")
        print()
        if somme["inseres"] == 0 and somme["ignores"] > 0:
            print(f"{self.titre} : RELANCE SANS EFFET -> 0 insertion, {somme['ignores']:_} doublons ignorés".replace("_", " "))
        else:
            print(f"{self.titre} : TERMINE -> {somme['inseres']:_} insérés, {somme['ignores']:_} ignorés, "
                  f"{somme['rejetes']:_} rejetés".replace("_", " "))
        return somme
