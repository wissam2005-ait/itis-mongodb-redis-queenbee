# Modèle de documents – QueenBee (J1-05)

Ce document décrit le modèle MongoDB du groupe pour les **inspections** et les **mesures**, et le lien entre une **ruche** et son **site**. Chaque choix est comparé à son équivalent relationnel.

Noms de champs : ceux du dépôt (`ruche_id`, `date`, `temperature`, `humidite`, `poids_kg`…), qui font foi dans tout le TP.

Les tailles citées ont été mesurées sur nos données avec `bsonsize()` par le script [mongo/taille_modeles_j1.js](../mongo/taille_modeles_j1.js) (lecture seule).

---

## 1. Schéma d'ensemble

```mermaid
erDiagram
    SITE ||--o{ HIVE : "site (code, référence)"
    HIVE ||--o{ INSPECTION : "ruche_id (référence)"
    HIVE ||--o{ MEASURE : "ruche_id (référence)"
    INSPECTION ||--|{ OBSERVATION : "imbriquée"

    SITE {
        string code "PostgreSQL + PostGIS (source de vérité)"
    }
    HIVE {
        ObjectId _id
        string code "RU-0142, identifiant métier"
        string site "référence vers le site"
        string espece
        bool actif
        array tags
        GeoJSON position "Point [longitude, latitude]"
    }
    INSPECTION {
        ObjectId _id
        string ruche_id "référence vers hives.code"
        date date
        string etat "bon, surveillance, critique"
        array observations "sous-documents imbriqués"
    }
    OBSERVATION {
        string type "couvain, varroa, note"
        string etat "couvain"
        int niveau "varroa"
        array photos "varroa, noms de fichiers"
        string texte "note"
    }
    MEASURE {
        ObjectId _id
        string ruche_id "référence vers hives.code"
        date date
        double temperature
        double humidite
        double poids_kg
    }
```

Version texte du même schéma :

```
 PostgreSQL + PostGIS          MongoDB (base queenbee)
 ┌──────────┐  site (code)   ┌─────────────┐  ruche_id   ┌──────────────────────────┐
 │  sites   │◄───────────────│    hives    │◄────────────│ inspections              │
 └──────────┘   référence    │ copie de    │  référence  │  observations [ ]  ◄── imbriquées
                             │ référence   │             └──────────────────────────┘
                             │ des ruches  │  ruche_id   ┌──────────────────────────┐
                             │             │◄────────────│ measures                 │
                             └─────────────┘  référence  │  1 document = 1 mesure   │
                                                         └──────────────────────────┘
```

**Règle appliquée** : on **imbrique** ce qui est lu avec son parent et reste borné (les observations dans l'inspection) ; on **référence** ce qui est partagé ou croît sans limite (le site partagé par plusieurs ruches, les inspections et les mesures d'une ruche).

---

## 2. Inspections : observations imbriquées

### Document d'exemple

```javascript
{
  _id: ObjectId("6b22a63737e6a409e7fef503"),
  ruche_id: "RU-0143",                       // référence vers hives.code
  date: ISODate("2026-12-16T10:30:00Z"),     // vraie date BSON
  etat: "surveillance",                      // bon | surveillance | critique
  observations: [                            // imbriquées : lues avec l'inspection
    { type: "couvain", etat: "irregulier" },
    { type: "varroa",  niveau: 5,
      photos: ["varroa_0143_01.jpg", "varroa_0143_02.jpg"] },
    { type: "note",    texte: "Controle recommande dans une semaine" }
  ]
}
```

Taille mesurée : **320 octets** pour 3 observations.

### Schéma

| Champ | Type | Obligatoire | Remarque |
|---|---|---|---|
| `_id` | ObjectId | oui | UUID généré par le client prévu au jour 2 (saisie hors connexion, J2-06) |
| `ruche_id` | string | oui | code de la ruche (`RU-xxxx`) |
| `date` | date | oui | date de l'inspection |
| `etat` | string | oui | `bon`, `surveillance` ou `critique` |
| `observations` | tableau de sous-documents | oui | forme variable selon `type` |
| `observations.type` | string | oui | `couvain`, `varroa`, `note` |
| `observations.etat` | string | selon le type | couvain : `compact`, `irregulier` |
| `observations.niveau` | int | selon le type | varroa : niveau d'infestation |
| `observations.photos` | tableau de string | non | noms de fichiers, pas les images elles-mêmes |
| `observations.texte` | string | selon le type | note libre (index texte prévu en J1-07) |

### Justification

Nous **imbriquons** les observations dans l'inspection, pour quatre raisons :

- **Lecture d'un bloc** : une inspection est toujours consultée avec toutes ses observations. Un seul `findOne` suffit, sans jointure.
- **Forme variable** : un couvain a un `etat`, un varroa un `niveau` et des `photos`, une note un `texte`. Un document accepte ces formes différentes sans colonnes vides.
- **Taille bornée** : une inspection correspond à une visite de terrain, soit quelques observations (3 dans nos données, 320 octets). Les photos ne sont pas stockées dans le document, seulement leurs noms de fichiers. Une inspection à 10 000 observations n'a pas de sens métier : ce serait le signe qu'il faut référencer.
- **Saisie hors connexion** : l'apiculteur saisit l'inspection complète sur le terrain, puis l'envoie en une seule écriture atomique. MongoDB garantit l'atomicité par document : on ne peut pas enregistrer une inspection à moitié.

### Équivalent relationnel

```sql
CREATE TABLE inspection (id UUID PRIMARY KEY, ruche_id VARCHAR REFERENCES ruche(code),
                         date TIMESTAMPTZ NOT NULL, etat VARCHAR NOT NULL);
CREATE TABLE observation (id SERIAL PRIMARY KEY, inspection_id UUID REFERENCES inspection(id),
                          type VARCHAR NOT NULL, etat VARCHAR, niveau INT, texte TEXT);
CREATE TABLE photo (id SERIAL PRIMARY KEY, observation_id INT REFERENCES observation(id),
                    fichier VARCHAR NOT NULL);

-- Relire une inspection complète : 3 tables et 2 jointures
SELECT i.*, o.type, o.etat, o.niveau, o.texte, p.fichier
FROM inspection i
JOIN observation o ON o.inspection_id = i.id
LEFT JOIN photo p  ON p.observation_id = o.id
WHERE i.id = '...';
```

En MongoDB : `db.inspections.findOne({ _id: ... })`. En SQL, la forme variable impose aussi des colonnes souvent vides (`niveau` n'a de sens que pour le varroa), et l'enregistrement d'une inspection demande une transaction sur trois tables.

---

## 3. Mesures : un document par mesure (modèle A)

### Document d'exemple

```javascript
{
  _id: ObjectId("6b22a638db9b9f904bdbd732"),
  ruche_id: "RU-0142",                       // référence vers hives.code
  date: ISODate("2026-12-16T09:00:00Z"),     // horodatage de la mesure
  temperature: 35.1,                         // °C, intérieur de la ruche
  humidite: 63,                              // %
  poids_kg: 28.6                             // kg
}
```

### Schéma

| Champ | Type | Obligatoire | Remarque |
|---|---|---|---|
| `_id` | ObjectId | oui | |
| `ruche_id` | string | oui | code de la ruche |
| `date` | date | oui | une mesure toutes les 15 minutes |
| `temperature` | double | oui | bornes plausibles contrôlées au jour 2 (J2-03) |
| `humidite` | double | oui | entre 0 et 100 |
| `poids_kg` | double | oui | positif |

Champs du cahier des charges commun absents du jeu initial (`temp_external_c`, `battery_pct`, `acoustic_activity_score`, `site_id`) : ils pourront être ajoutés par document sans migration.

### Comparaison des trois modèles (mesurée)

Hypothèse : 400 ruches × 96 mesures par jour × 365 jours, soit **14 016 000 mesures par an**.

| Modèle | Taille d'un document | Mesures par document | Documents par an | Volume par an | Part de la limite de 16 Mo |
|---|---:|---:|---:|---:|---:|
| **A. Un document par mesure** (retenu) | 111 o | 1 | 14 016 000 | 1,45 Go | 0,001 % |
| B. Regroupement horaire | 389 o | 4 | 3 504 000 | 1,27 Go | 0,002 % |
| C. Regroupement journalier | 7,2 Ko | 96 | 146 000 | 1,00 Go | 0,044 % |

Volumes avant compression et hors index.

### Justification

Nous retenons le **modèle A, un document par mesure**, pour cinq raisons :

1. **Le gain du regroupement est faible à notre cadence.** À une mesure toutes les 15 minutes, un document horaire ne contient que 4 mesures : il ne fait gagner que 12 % de volume (1,27 Go contre 1,45 Go). Le regroupement journalier gagne 31 %, au prix d'un document réécrit 96 fois par jour.
2. **Écriture simple et idempotente.** Chaque message capteur devient un `insertOne`. Un index unique `{ ruche_id: 1, date: 1 }` suffit à rejeter un message renvoyé deux fois par un capteur. Avec un regroupement, il faut un `$push` dans un document existant, gérer sa création (upsert) et éviter les doublons à l'intérieur du tableau.
3. **Requêtes directes.** Les mesures d'une ruche sur une période se lisent avec un filtre et un tri sur l'index `{ ruche_id: 1, date: -1 }` (J1-07). Avec des regroupements, il faut d'abord dérouler le tableau (`$unwind`) pour filtrer ou agréger mesure par mesure.
4. **Mesures en retard ou hors connexion.** Une mesure arrivée en retard s'insère comme les autres. Dans un regroupement, elle doit retrouver le bon document et la bonne place dans son tableau.
5. **Taille bornée par construction.** Un document de mesure fait une centaine d'octets et ne grandit jamais. Aucun tableau ne croît sans limite.

**Coût assumé** : le modèle A crée 4 fois plus de documents que le modèle B, donc 4 fois plus d'entrées dans chaque index (14 millions par an et par index). C'est le principal argument du regroupement. Nous le mesurerons sur le jeu volumineux (J1-06, J1-07).

**Piste d'amélioration** : les collections *time series* de MongoDB (`timeseries: { timeField: "date", metaField: "ruche_id" }`) font ce regroupement en interne tout en gardant un document par mesure pour l'application. Elles combinent les avantages des modèles A et C. Pour la conservation longue, les mesures brutes pourraient aussi être remplacées après quelques mois par des agrégats journaliers (modèle C, voir J3, cycle de vie).

### Équivalent relationnel

```sql
CREATE TABLE mesure (
  ruche_id    VARCHAR REFERENCES ruche(code),
  date        TIMESTAMPTZ NOT NULL,
  temperature NUMERIC(4,1), humidite NUMERIC(4,1), poids_kg NUMERIC(5,2),
  PRIMARY KEY (ruche_id, date)
);
```

Le modèle A correspond exactement à une table relationnelle, et PostgreSQL saurait stocker 14 millions de lignes par an. Nous plaçons pourtant les mesures dans MongoDB pour trois raisons :

- **Isoler le flux** : un flux d'écriture continu, sans relation, reste hors de la base transactionnelle du cœur métier.
- **Faire évoluer le format** : on ajoute un capteur (température extérieure, batterie) sans migration de schéma.
- **Garder des pistes** : collection *time series* et partitionnement par `ruche_id`.

Ce choix porte surtout sur l'exploitation, pas sur une impossibilité du relationnel.

---

## 4. Lien ruche ↔ site : référencer

### Document d'exemple

```javascript
// hives : la ruche référence son site par son code
{
  code: "RU-0142",
  site: "Kolda-03",                          // référence, pas de copie du site
  espece: "Apis mellifera",
  actif: true,
  tags: ["colline", "ombre"],
  position: { type: "Point", coordinates: [-14.95, 12.88] }   // [longitude, latitude]
}
```

### Justification

Nous **référençons** le site (champ `site` contenant son code), sans copier ses informations dans chaque ruche, pour trois raisons :

- **Site partagé** : 8 sites pour 400 ruches, soit environ 50 ruches par site. Copier le site (nom, coopérative, pays, zone géographique) dans chaque ruche obligerait à modifier 50 documents à chaque changement, avec un risque d'incohérence.
- **Source de vérité ailleurs** : les sites restent dans PostgreSQL + PostGIS, imposé par le cahier des charges commun. MongoDB n'en garde que l'identifiant.
- **Lecture rarement conjointe** : afficher une inspection ou une mesure n'exige pas le détail du site. Quand il le faut, une jointure côté application ou un `$lookup` (jour 2) suffit.

L'imbrication aurait l'avantage d'une lecture en un seul document. Elle se justifierait pour une donnée lue à chaque fois avec la ruche et presque jamais modifiée. Ce n'est pas le cas du site.

### Ruche ↔ inspections et ruche ↔ mesures : référencer aussi

Les inspections et les mesures référencent la ruche par `ruche_id`. Il ne faut surtout pas les imbriquer dans la ruche : ces relations « un à beaucoup » **croissent sans limite**. À raison de 96 mesures par jour d'environ 80 octets chacune, une ruche accumulerait près de 2,8 Mo par an dans son document. Elle atteindrait la limite de 16 Mo en moins de 6 ans, et le document serait réécrit toutes les 15 minutes.

### Équivalent relationnel

Une clé étrangère `ruche.site_code REFERENCES site(code)` et un `JOIN`. C'est le même choix (référencer), mais sans contrainte d'intégrité côté MongoDB : rien n'empêche une ruche de référencer un site inexistant. Ce contrôle relève de l'API ou de la validation (jour 2).

---

## 5. Synthèse : documents ou relationnel

| Relation | Choix MongoDB | Équivalent relationnel | Coût de lecture |
|---|---|---|---|
| Inspection → observations | **Imbriquer** (1 à peu, lus ensemble, bornés) | 3 tables (inspection, observation, photo) | 1 document contre 2 jointures |
| Ruche → mesures | **Référencer** par `ruche_id`, 1 document par mesure | table `mesure`, clé étrangère | identique : filtre + index |
| Ruche → inspections | **Référencer** par `ruche_id` (croissance illimitée) | clé étrangère | identique |
| Ruche → site | **Référencer** par le code du site (donnée partagée) | clé étrangère + `JOIN` | `$lookup` ou jointure applicative si besoin |

## 6. Limites

- **Pas d'intégrité référentielle** : MongoDB ne vérifie pas que `ruche_id` ou `site` existent. Ce contrôle est à porter par l'API et le schéma de validation (J2-03, J2-05).
- **Donnée dupliquée** : `hives` est une copie de référence des ruches de PostgreSQL et doit être resynchronisée quand une ruche change.
- **Volume d'index** : le modèle A multiplie les entrées d'index ; l'effet réel sera mesuré en J1-07 sur 100 000 mesures ou plus.
