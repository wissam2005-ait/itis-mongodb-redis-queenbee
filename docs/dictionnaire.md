# Dictionnaire de données – QueenBee (J1-08)

Première brique de la fiche de gouvernance (axe 1 · Catalogue, axe 2 · Classification). Pour chaque collection MongoDB : champ, type, description, exemple et niveau de sensibilité.

Ce dictionnaire est **contrôlé automatiquement** par le script [mongo/dictionnaire_j1.js](../mongo/dictionnaire_j1.js). Le script inspecte tous les documents (dont les 115 200 mesures générées), relève les types BSON réels et signale tout champ présent en base mais absent de ce dictionnaire. Dernier contrôle : **0 champ non documenté, 0 champ documenté absent : DICTIONNAIRE A JOUR**.

```bash
docker exec -i queenbee-mongodb mongosh queenbee --quiet --file /dev/stdin < mongo/dictionnaire_j1.js
```

Base : `queenbee` (MongoDB 7). Noms de champs : ceux du dépôt, qui font foi dans tout le TP.

## Niveaux de sensibilité

| Niveau | Définition | Exemples dans QueenBee |
|---|---|---|
| **Public** | Peut être publié sans risque | espèce d'abeille |
| **Interne** | Réservé aux utilisateurs de la plateforme ; une fuite n'a pas de conséquence grave | mesures des capteurs, état d'une inspection, code de ruche |
| **Sensible** | Une fuite crée un risque concret pour l'association ou les apiculteurs | **position GPS des ruches** (cible de vol), photos de terrain, notes libres |
| **Personnel** | Permet d'identifier une personne (apicultrice, apiculteur, bénéficiaire) ; soumis aux règles de protection des données | identité, téléphone, auteur d'une saisie (prévu au jour 2) |

Aujourd'hui, **aucune donnée personnelle** n'est stockée dans MongoDB : l'identité des apiculteurs reste dans PostgreSQL (cahier des charges commun). Le champ « auteur de la saisie » arrivera au jour 2 (J2-09) et sera classé Personnel.

---

## Collection `hives` (408 documents)

Copie de référence des ruches ; la source de vérité est PostgreSQL + PostGIS.

| Champ | Type BSON | Obligatoire | Description | Exemple | Sensibilité |
|---|---|---|---|---|---|
| `_id` | objectId | oui | Identifiant technique généré par MongoDB | `ObjectId("…a3b309")` | Interne |
| `code` | string | oui | Identifiant métier de la ruche, unique, référencé par `ruche_id` | `"RU-0142"` | Interne |
| `site` | string | oui | Code du site où se trouve la ruche (référence vers PostgreSQL) | `"Kolda-03"` | Interne |
| `espece` | string | oui | Espèce ou sous-espèce d'abeille | `"Apis mellifera"` | Public |
| `actif` | bool | oui | Ruche en service (`true`) ou non (hivernage, maintenance) | `true` | Interne |
| `tags` | array de string | oui | Caractéristiques libres de l'emplacement | `["colline", "ombre"]` | Interne |
| `position` | object (GeoJSON Point) | oui | Position géographique de la ruche, indexée en `2dsphere` | `{ type: "Point", coordinates: [...] }` | **Sensible** |
| `position.type` | string | oui | Toujours `"Point"` | `"Point"` | Sensible |
| `position.coordinates` | array de 2 double | oui | `[longitude, latitude]`, dans cet ordre (GeoJSON) | `[-14.95, 12.88]` | **Sensible** |
| `reine` | int ou null | non | Année de la reine ; `null` = présente mais inconnue (ajouté en J1-03 sur 2 ruches de test) | `2026` | Interne |
| `origine` | string | non | Traçabilité : `"generateur_j1_06"` pour les 400 ruches générées, absent pour les données importées | `"generateur_j1_06"` | Interne |

**Pourquoi la position est Sensible** : elle permet de localiser une ruche précise, donc de la voler. Elle ne doit pas apparaître dans les journaux ni dans les clés Redis. Elle ne doit être exposée par l'API qu'aux rôles qui en ont besoin.

## Collection `inspections` (5 documents)

Inspections de terrain, saisies hors connexion ; les observations sont imbriquées (voir [modele_documents.md](modele_documents.md)).

| Champ | Type BSON | Obligatoire | Description | Exemple | Sensibilité |
|---|---|---|---|---|---|
| `_id` | objectId | oui | Identifiant de l'inspection (UUID généré par le client prévu en J2-06) | `ObjectId("…fef4ff")` | Interne |
| `ruche_id` | string | oui | Code de la ruche inspectée (référence vers `hives.code`) | `"RU-0202"` | Interne |
| `date` | date | oui | Date et heure de l'inspection (UTC) | `ISODate("2026-12-17T11:00Z")` | Interne |
| `etat` | string | oui | Bilan : `bon`, `surveillance` ou `critique` | `"critique"` | Interne |
| `observations` | array d'objets | oui | Observations de la visite, forme variable selon `type` | `[{ type: "varroa", niveau: 8, … }]` | Interne |
| `observations[].type` | string | oui | `couvain`, `varroa` ou `note` | `"varroa"` | Interne |
| `observations[].etat` | string | si couvain | État du couvain : `compact`, `irregulier` | `"compact"` | Interne |
| `observations[].niveau` | int | si varroa | Niveau d'infestation par le varroa | `8` | Interne |
| `observations[].photos` | array de string | non | Noms des fichiers photo (les images ne sont pas dans la base) | `["varroa_0202.jpg"]` | **Sensible** |
| `observations[].texte` | string | si note | Note libre de l'apiculteur, indexée en texte (`french`) | `"Intervention necessaire"` | **Sensible** |

**Pourquoi photos et texte sont Sensibles** : une photo peut montrer l'emplacement du rucher ou une personne. Une note libre peut contenir un nom ou une indication de lieu. Ce texte n'est pas contrôlé. Il faut le traiter comme potentiellement sensible et ne jamais le recopier dans les journaux.

## Collection `measures` (115 210 documents)

Mesures des capteurs : un document par mesure, une mesure toutes les 15 minutes par ruche.

| Champ | Type BSON | Obligatoire | Description | Exemple | Sensibilité |
|---|---|---|---|---|---|
| `_id` | objectId | oui | Identifiant technique | `ObjectId("…dbd72b")` | Interne |
| `ruche_id` | string | oui | Code de la ruche mesurée (référence vers `hives.code`) | `"RU-0142"` | Interne |
| `date` | date | oui | Horodatage de la mesure (UTC) | `ISODate("2026-12-16T08:00Z")` | Interne |
| `temperature` | double (int si entier) | oui | Température intérieure de la ruche, en °C | `34.5` | Interne |
| `humidite` | double (int si entier) | oui | Humidité relative, en %, de 0 à 100 | `65` | Interne |
| `poids_kg` | double (int si entier) | oui | Poids de la ruche, en kg, positif | `28.4` | Interne |
| `origine` | string | non | Traçabilité : `"generateur_j1_06"` pour les 115 200 mesures générées | `"generateur_j1_06"` | Interne |

Correspondance avec le message capteur du cahier des charges commun : `hive_id` → `ruche_id`, `timestamp` → `date`, `temp_internal_c` → `temperature`, `humidity_pct` → `humidite`, `weight_kg` → `poids_kg`. Les champs `temp_external_c`, `site_id`, `acoustic_activity_score` et `battery_pct` sont absents du jeu initial.

### Constat de qualité : types numériques mélangés

Le catalogue a révélé que `temperature`, `humidite` et `poids_kg` ne sont pas toujours du même type. Les valeurs entières sont stockées en `int` par l'import et par le pilote, les autres en `double` :

| Champ | `double` | `int` |
|---|---:|---:|
| `temperature` | 103 287 | 11 923 |
| `humidite` | 103 811 | 11 399 |
| `poids_kg` | 114 058 | 1 152 |

Les requêtes et les agrégations n'en souffrent pas : MongoDB compare `int` et `double` comme des nombres. En revanche, **le schéma de validation du jour 2 (J2-03) devra accepter les deux**, avec `bsonType: ["double", "int"]` ou `"number"`. Sinon, il rejetterait environ 10 % des mesures valides.

---

## Clés Redis (prévues au jour 3)

Le catalogue couvre aussi Redis. Les clés ci-dessous sont prévues par l'architecture cible et seront détaillées en J3-01. **Règle** : aucune donnée personnelle ni position GPS dans un nom de clé ou une valeur Redis.

| Clé | Type | Rôle | Durée de vie | Sensibilité |
|---|---|---|---|---|
| `synthese:<site>` | chaîne (JSON) | Cache du rapport par site (tableau de bord) | courte, à définir (J3-02) | Interne |
| `session:<jti>` | hachage | Session d'un utilisateur connecté | celle du jeton (J3-04) | Personnel |
| `echecs:<login>` | compteur | Échecs de connexion, blocage après 5 (UC-T01) | quelques minutes (J3-05) | Personnel |
| `debit:<ip>` | compteur | Limitation de débit de l'API | 1 minute (J3-06) | Interne |
| `alertes:<site>` | canal pub/sub | Diffusion des alertes de risque | aucune (message non stocké) | Interne |

## Responsables des données

| Collection | Responsable |
|---|---|
| `hives` | *à compléter (membre du groupe)* |
| `inspections` | *à compléter* |
| `measures` | *à compléter* |

Un propriétaire de données par collection est demandé dans la fiche de gouvernance (chapitre 7, point 9).
