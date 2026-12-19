# QueenBee – Environnement MongoDB, Redis et PostgreSQL

Environnement Docker utilisé dans le cadre de la formation **MongoDB et Redis – Projet QueenBee**, Master 1 Dev – École INGETIS.

Ce dépôt fournit un environnement prêt à l'emploi pour manipuler MongoDB et Redis à partir d'un jeu de données synthétique inspiré du projet QueenBee.

Il contient aussi une **chaîne d'ingestion complète** (section 13) : des données fictives générées dans `data/` sont envoyées par des scripts Python à une **API de contrôle**, qui les valide, élimine les doublons et les range dans **PostgreSQL**, **MongoDB** et **Redis**. Les règles suivies sont décrites dans le document de gouvernance `docs/gouvernance.pdf`.

---

## 1. Prérequis

- Docker
- Docker Compose
- Python 3 (facultatif : pour générer les données et lancer les scripts depuis la machine ; bibliothèque standard uniquement)

Vérifier les installations :

```bash
docker --version
docker compose version
```

## 2. Démarrer les services

**Une seule fois, avant la première commande Docker**, créer à la racine du projet un fichier `.env` avec ces trois lignes, en choisissant vos propres mots de passe :

```ini
POSTGRES_USER=queenbee_admin
POSTGRES_PASSWORD=choisir-un-mot-de-passe
API_DB_PASSWORD=choisir-un-autre-mot-de-passe
```

- `POSTGRES_USER` et `POSTGRES_PASSWORD` : compte administrateur de PostgreSQL.
- `API_DB_PASSWORD` : mot de passe du compte limité `queenbee_api` utilisé par l'API.

Le fichier `.env` est ignoré par Git : il ne doit jamais être commité. Sans lui, **toutes** les commandes `docker compose` s'arrêtent sur une erreur (`required variable ... is missing a value`).

Démarrer l'environnement complet :

```bash
docker compose up -d
```

Cette commande démarre **MongoDB**, **Redis**, **PostgreSQL** et l'**API de contrôle**, puis lance le service d'**ingestion**, qui remplit les trois bases (voir section 13).

**Pour refaire les exercices du jour 1 sur une base vide** (sections 4 et 5), démarrer seulement MongoDB et Redis, sinon l'ingestion remplit les collections et `import_data.sh` refusera de s'exécuter :

```bash
docker compose up -d mongodb redis
```

## 3. Vérifier les conteneurs

```bash
docker compose ps
```

Les bases et l'API doivent être à l'état `Up (healthy)`. Le service d'ingestion s'arrête tout seul une fois son travail terminé : il apparaît comme `Exited (0)` avec `docker compose ps -a`.

| Service | Conteneur | Port (machine locale uniquement) |
|---|---|---|
| MongoDB | `queenbee-mongodb` | `27017` |
| Redis | `queenbee-redis` | `6379` |
| PostgreSQL + PostGIS | `queenbee-postgres` | `5433` (5432 est souvent pris par un PostgreSQL installé sur la machine) |
| API de contrôle | `queenbee-api` | `8000` |
| Ingestion (à usage unique) | `queenbee-ingestion` | aucun |

## 4. Importer les données QueenBee

Le dépôt contient trois fichiers JSON :

- `data/hives.json` : données des ruches.
- `data/inspections.json` : inspections et observations.
- `data/measures.json` : mesures des capteurs.

Pour importer les données dans MongoDB, exécuter :

```bash
./scripts/import_data.sh
```

Le script réalise automatiquement les opérations suivantes :

1. Vérification de la présence des fichiers JSON.
2. Vérification du démarrage du conteneur MongoDB.
3. Vérification que les collections sont vides.
4. Importation des ruches.
5. Importation des inspections.
6. Importation des mesures.
7. Conversion des champs `date` en véritables dates BSON.
8. Affichage du nombre de documents importés.

### Volumétrie attendue

| Collection | Nombre de documents |
|---|---:|
| `hives` | 5 |
| `inspections` | 5 |
| `measures` | 10 |
| **Total** | **20** |

**Important :** le script refuse de réimporter les données si une des collections contient déjà des documents. Cette protection évite les doublons.

Ce script appartient au jour 1 : il doit être lancé **avant** l'ingestion de la section 13, sur un environnement démarré avec `docker compose up -d mongodb redis`.

## 5. Vérifier les données importées

Après l'importation, exécuter le script de vérification :

```bash
docker exec -i queenbee-mongodb mongosh queenbee --quiet < scripts/verify_data.js
```

Ce script vérifie automatiquement :

- Le nombre de documents dans chaque collection.
- Le type BSON des champs `date`.
- La structure GeoJSON des positions des ruches.
- La présence d'une observation contenant le mot `frelon`.

Résultat attendu :

```text
VERIFICATION REUSSIE
```

Ce contrôle attend exactement les 20 documents du jour 1. Après l'ingestion de la section 13 ou la génération du jour 1 (`scripts/generate_measures.js`), il signale donc un écart de volume : c'est normal.

## 6. Accéder à MongoDB

Ouvrir le shell MongoDB :

```bash
docker exec -it queenbee-mongodb mongosh queenbee
```

Quelques commandes utiles :

```javascript
// Afficher les collections
show collections

// Compter les documents
db.hives.countDocuments()
db.inspections.countDocuments()
db.measures.countDocuments()

// Afficher les ruches
db.hives.find().pretty()

// Afficher une ruche précise
db.hives.findOne({ code: "RU-0142" })

// Afficher les inspections
db.inspections.find().pretty()

// Afficher les mesures
db.measures.find().pretty()

// Quitter le shell
exit
```

**Base de données :** `queenbee`

## 7. Accéder à Redis

Ouvrir le terminal Redis :

```bash
docker exec -it queenbee-redis redis-cli
```

Tester la connexion :

```redis
PING
```

Résultat attendu :

```text
PONG
```

Tester l'écriture et la lecture :

```redis
SET formation "MongoDB et Redis"
GET formation
```

Supprimer la clé de test :

```redis
DEL formation
```

Quitter Redis :

```redis
EXIT
```

**Accès Redis :**

- Conteneur : `queenbee-redis`
- Port : `6379`

## 8. Consulter les logs

Logs MongoDB :

```bash
docker compose logs -f mongodb
```

Logs Redis :

```bash
docker compose logs -f redis
```

Afficher les logs sans suivre leur évolution :

```bash
docker compose logs mongodb
docker compose logs redis
```

## 9. Arrêter et redémarrer les services

Arrêter les conteneurs sans supprimer les données :

```bash
docker compose stop
```

Redémarrer les conteneurs :

```bash
docker compose start
```

Arrêter et supprimer les conteneurs et le réseau :

```bash
docker compose down
```

### Remise à zéro complète

Pour supprimer également les volumes et toutes les données persistantes :

```bash
docker compose down -v
docker compose up -d mongodb redis
```

Puis réimporter les données du jour 1 :

```bash
./scripts/import_data.sh
```

Pour retrouver l'environnement complet (jour 1 + ingestion), lancer ensuite le reste des services :

```bash
docker compose up -d
```

**Attention :** la commande `docker compose down -v` supprime les volumes Docker et donc **toutes** les données persistantes de MongoDB, Redis et PostgreSQL. À utiliser uniquement pour une remise à zéro volontaire. Les données de l'ingestion se recréent à l'identique (section 13), mais pas celles saisies à la main.

## 10. Comprendre le modèle de données pédagogique

Le jeu de données fourni dans ce dépôt est un **sous-ensemble pédagogique adapté aux exercices de la formation MongoDB**.

Il reprend les noms de champs utilisés dans les supports de cours :

| Collection | Champs principaux |
|---|---|
| `hives` | `code`, `site`, `espece`, `actif`, `tags`, `position` |
| `inspections` | `ruche_id`, `date`, `etat`, `observations` |
| `measures` | `ruche_id`, `date`, `temperature`, `humidite`, `poids_kg` |

Les inspections contiennent notamment des observations embarquées relatives au couvain, au varroa et aux notes.

Les positions géographiques des ruches utilisent le format GeoJSON :

```javascript
position: {
    type: "Point",
    coordinates: [longitude, latitude]
}
```

Les dates des inspections et des mesures sont converties en BSON Date pendant l'importation.

### Différence avec le cahier des charges commun QueenBee

Le cahier des charges fonctionnel commun QueenBee présente un modèle métier plus large, comprenant notamment :

- Les utilisateurs et leurs rôles.
- Les ruches et les capteurs associés.
- Les sites et les coopératives.
- Les mesures IoT.
- Les inspections.
- Les récoltes.
- Les alertes.
- La gestion des données hors ligne et leur synchronisation.

Le format de message capteur présenté dans le cahier des charges utilise notamment les champs suivants :

| Cahier des charges commun | Modèle pédagogique MongoDB |
|---|---|
| `hive_id` | `ruche_id` |
| `timestamp` | `date` |
| `weight_kg` | `poids_kg` |
| `temp_internal_c` | `temperature` |
| `humidity_pct` | `humidite` |

Le cahier des charges comporte également d'autres informations, comme `site_id`, `temp_external_c`, `acoustic_activity_score` et `battery_pct`, qui ne sont pas présentes dans notre jeu de données initial.

**Le dépôt ne constitue donc pas l'implémentation complète du modèle métier QueenBee.** Il sert de support pratique à l'apprentissage de MongoDB et Redis, en cohérence avec les exemples présentés pendant le cours.

## 11. Volume des données et démonstration des performances

Le jeu de données initial contient seulement 20 documents.

Ce volume réduit est volontaire. Il permet aux étudiants de comprendre la structure des documents, d'effectuer des requêtes, de réaliser des agrégations et de manipuler les différents types d'index.

En revanche, ces 20 documents ne sont pas suffisants pour tirer des conclusions pertinentes sur les performances de l'indexation.

Un jeu de données plus volumineux sera préparé séparément pour les démonstrations de performances :

- Comparaison `COLLSCAN` et `IXSCAN`.
- Analyse des documents examinés et retournés.
- Utilisation de `explain("executionStats")`.
- Comparaison avant et après création d'index.

Le dépôt de départ reste ainsi léger et facile à installer pour tous les étudiants.

## 12. Informations techniques

| Élément | Configuration |
|---|---|
| MongoDB | `mongo:7` |
| Redis | `redis:7-alpine` |
| Base MongoDB | `queenbee` |
| Conteneur MongoDB | `queenbee-mongodb` |
| Conteneur Redis | `queenbee-redis` |
| Port MongoDB | `27017` |
| Port Redis | `6379` |
| PostgreSQL | `postgis/postgis:16-3.4`, base `queenbee`, conteneur `queenbee-postgres`, port `5433` |
| API de contrôle | FastAPI (Python 3.12), conteneur `queenbee-api`, port `8000` |
| Ingestion | Python 3.12, bibliothèque standard, conteneur `queenbee-ingestion` |
| Secrets | fichier `.env` (ignoré par Git), à créer comme indiqué en section 2 |
| Persistance | Volumes Docker (`mongo_data`, `redis_data`, `postgres_data`) |

Cet environnement est destiné à un usage pédagogique local. Il n'est pas configuré pour une utilisation en production : seul PostgreSQL a un mot de passe, MongoDB et Redis n'en ont pas encore (tous les ports ne sont ouverts que sur `127.0.0.1`).

## 13. Ingestion des données : PostgreSQL, MongoDB et Redis via l'API de contrôle

### 13.1 Principe

Aucun script n'écrit directement dans une base : tout passe par l'**API de contrôle**, qui vérifie chaque donnée, refuse les doublons et l'envoie dans la bonne base. Les choix (pourquoi collecter, format, stockage, durée de conservation) sont justifiés dans `docs/gouvernance.pdf`.

```text
 data/  (7 fichiers JSON générés par ingestion/generate_data.py)
   |
   |  import_postgres.py -> import_mongo.py -> import_redis.py -> verifier_ingestion.py
   v
 API de contrôle (FastAPI, port 8000)
   1. valide format et valeurs        -> sinon : rejet (noté dans rejets_ingestion)
   2. refuse les doublons             -> sinon : ignoré
   3. écrit dans SA base
   |                      |                        |
   v                      v                        v
 PostgreSQL            MongoDB                   Redis
 coopératives, sites,  inspections, mesures,     dernier état des ruches,
 apiculteurs, ruches,  copie des ruches (hives)  classement des risques, alertes
 récoltes
```

### 13.2 Générer les données fictives

```bash
python ingestion/generate_data.py
```

Le script crée 7 fichiers dans `data/` avec une graine fixe (2026) : **le même lancement produit toujours exactement les mêmes fichiers** (empreintes SHA-256 affichées). Les fichiers du jour 1 (`hives.json`, `inspections.json`, `measures.json`) ne sont pas modifiés.

| Fichier | Lignes | Base cible | Clé unique (anti-doublon) |
|---|---:|---|---|
| `sites.json` | 8 | PostgreSQL + PostGIS | `code` |
| `cooperatives.json` | 25 | PostgreSQL | `code` |
| `apiculteurs.json` | 100 | PostgreSQL | `id` (UUID) et `email` |
| `ruches.json` | 400 | PostgreSQL + copie MongoDB `hives` | `code` (RU-2001 à RU-2400) |
| `recoltes.json` | 802 | PostgreSQL | (`ruche_code`, `date_recolte`) |
| `inspections_generees.json` | 1 200 | MongoDB `inspections` | `_id` (UUID) |
| `mesures.json` | 115 200 | MongoDB `measures` | (`ruche_id`, `date`) |

Les personnes sont fictives (e-mails en `example.org`, téléphones volontairement invalides). Résultat attendu : `GENERATION REUSSIE : 0 doublon, 0 référence cassée`.

### 13.3 Lancer l'ingestion

`docker compose up -d` lance l'ingestion automatiquement, une fois PostgreSQL, MongoDB, Redis et l'API prêts. Pour lire son rapport :

```bash
docker compose logs --no-log-prefix ingestion
```

Pour la relancer à la main :

```bash
docker compose run --rm ingestion
```

Les quatre étapes s'enchaînent (`ingestion/lancer.sh`) et s'arrêtent à la première erreur :

1. `import_postgres.py` : sites, coopératives, apiculteurs, ruches, récoltes (dans l'ordre des clés étrangères) ;
2. `import_mongo.py` : inspections et mesures, envoyées par lots de 1 000 ;
3. `import_redis.py` : recalcul de Redis depuis MongoDB ;
4. `verifier_ingestion.py` : comparaison des bases avec les fichiers.

Résultats attendus :

| Lancement | Résultat |
|---|---|
| Premier | PostgreSQL : 1 335 insérés ; MongoDB : 116 400 insérés ; Redis : 400 états et 8 classements ; `INGESTION REUSSIE` (environ 35 s) |
| Suivants | `RELANCE SANS EFFET -> 0 insertion`, toutes les lignes sont ignorées comme doublons ; `INGESTION REUSSIE` |

Les scripts fonctionnent aussi depuis la machine, sans Docker, tant que l'API tourne :

```bash
python ingestion/import_postgres.py
python ingestion/import_mongo.py
python ingestion/import_redis.py
python ingestion/verifier_ingestion.py
```

### 13.4 L'API de contrôle

Documentation interactive : <http://127.0.0.1:8000/docs>

| Route | Rôle | Base |
|---|---|---|
| `POST /sites`, `/cooperatives`, `/apiculteurs`, `/recoltes` | référentiel | PostgreSQL |
| `POST /ruches` | ruches | PostgreSQL + copie MongoDB `hives` |
| `POST /inspections` | inspections ; alerte Redis si `etat` = `critique` | MongoDB |
| `POST /mesures` | mesures ; met à jour `ruche:<code>` et `risque:<site>` | MongoDB + Redis |
| `POST /admin/redis/reconstruire` | efface et recalcule les clés Redis depuis MongoDB | Redis |
| `GET /risques/{site}` | classement des ruches les plus à risque d'un site | Redis |
| `GET /stats` | comptages des trois bases et contrôle des doublons | les trois |
| `GET /sante` | état des trois bases et des index uniques | les trois |

Chaque `POST` reçoit une **liste** de données et renvoie `{ lus, inseres, ignores, rejetes, rejets }`. Contrôles appliqués : champs obligatoires et types, bornes (`humidite` 0–100, `poids_kg` > 0, `temperature` -10 à 70 °C), valeurs autorisées, champs inconnus refusés, références existantes, clé commençant par `$` refusée (HTTP 400).

Exemples :

```bash
curl -s localhost:8000/sante
curl -s localhost:8000/stats
curl -s "localhost:8000/risques/Ziguinchor-01?n=5"
```

Le classement `risque:<site>` expire au bout d'**1 heure** (règle de gouvernance). Si `GET /risques/...` répond « aucun classement », le recalculer :

```bash
python ingestion/import_redis.py
```

### 13.5 Tester et contrôler

Test automatique de l'API (18 contrôles : validation, doublons, injection `$where`, alerte Redis, droits PostgreSQL). Il utilise des données de test (`Test-99`, `RU-90xx`) et ne supprime que celles-ci à la fin :

```bash
python api/test_controle.py
```

Résultat attendu : `18/18 contrôles réussis` puis `TEST API REUSSI`.

Contrôle direct dans les bases (lecture seule) :

```bash
docker exec queenbee-postgres psql -U queenbee_admin -d queenbee -c "SELECT count(*) FROM ruche"
docker exec queenbee-mongodb mongosh queenbee --quiet --eval 'db.measures.countDocuments({ origine: "import" })'
docker exec queenbee-redis redis-cli HGETALL ruche:RU-2112
```

`queenbee_admin` est la valeur de `POSTGRES_USER` proposée en section 2 ; adapter si une autre valeur a été choisie dans `.env`.

### 13.6 Sécurité

- Les mots de passe PostgreSQL sont dans `.env` (ignoré par Git).
- L'API se connecte à PostgreSQL avec le compte `queenbee_api`, qui peut lire et insérer mais **ni modifier ni supprimer** (`postgres/init/02_role_api.sh`).
- Les conteneurs de l'API et de l'ingestion ne tournent pas en `root`.
- Les identités des apiculteurs restent dans PostgreSQL : MongoDB ne connaît que `auteur_id` (UUID) et Redis ne contient ni nom ni position GPS.
- Limite connue : MongoDB et Redis n'ont pas encore de mot de passe (prévu en J3).

### 13.7 Fichiers de l'ingestion

| Chemin | Rôle |
|---|---|
| `ingestion/generate_data.py` | génération des données fictives dans `data/` |
| `ingestion/commun.py` | envoi par lots à l'API, reprises, rapport |
| `ingestion/import_*.py`, `verifier_ingestion.py` | les quatre étapes de l'ingestion |
| `ingestion/lancer.sh`, `ingestion/Dockerfile` | service Docker `ingestion` |
| `api/app/main.py`, `api/app/modeles.py` | API de contrôle : routes et règles de validation |
| `api/test_controle.py` | test automatique de l'API |
| `postgres/init/01_schema.sql` | tables PostgreSQL, clés primaires, contraintes (créées au premier démarrage) |
| `postgres/init/02_role_api.sh` | compte limité de l'API |

Le schéma PostgreSQL n'est créé que sur un volume vide. Après une modification de `01_schema.sql`, il faut supprimer le volume (`docker compose down -v`, ce qui efface toutes les données) puis relancer.

## 14. Documents du projet

| Document | Contenu |
|---|---|
| `docs/gouvernance.pdf` | gouvernance des données et stratégie d'ingestion : pourquoi collecter, organisation et formats, collecte, stockage, durée de conservation |
| `docs/decision.pdf` | choix de la base pour chaque concept (J1-04) |
| `docs/modele_documents.md` | modèle des documents MongoDB (J1-05) |
| `docs/dictionnaire.md` | dictionnaire de données (J1-08) |
| `docs/rapport_complet.pdf` | rapport complet du projet : architecture, modèle de données, ingestion, index et performances (J1-07), gouvernance, limites |
| `docs/presentation_queenbee.pptx` | présentation orale du projet (7 slides) |
| `docs/captures.pdf`, `screenshots/` | captures d'écran de l'exécution (jour 1 et ingestion) |
| `docs/livrable-1.pdf` | premier livrable |

---

*Formation MongoDB & Redis – Cas pratique QueenBee*  
*École INGETIS – Master 1 Dev*
