-- QueenBee : référentiel relationnel (source de vérité)
-- Exécuté automatiquement au PREMIER démarrage du conteneur (volume vide).
-- Anti-doublon : chaque table a une clé primaire ou une contrainte UNIQUE ;
-- l'API insère avec ON CONFLICT DO NOTHING.

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE site (
    code        text PRIMARY KEY CHECK (code ~ '^[A-Za-z]+-[0-9]{2}$'),
    nom         text NOT NULL,
    ville       text NOT NULL,
    pays        text NOT NULL CHECK (pays IN ('Sénégal', 'Côte d''Ivoire', 'Cameroun')),
    position    geography(Point, 4326) NOT NULL,
    origine     text NOT NULL DEFAULT 'api',
    cree_le     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE cooperative (
    code          text PRIMARY KEY CHECK (code ~ '^COOP-[0-9]{2}$'),
    nom           text NOT NULL,
    site_code     text NOT NULL REFERENCES site (code),
    pays          text NOT NULL CHECK (pays IN ('Sénégal', 'Côte d''Ivoire', 'Cameroun')),
    date_creation date,
    origine       text NOT NULL DEFAULT 'api',
    cree_le       timestamptz NOT NULL DEFAULT now()
);

-- Données PERSONNELLES : elles ne sortent jamais de PostgreSQL
CREATE TABLE apiculteur (
    id               uuid PRIMARY KEY,
    prenom           text NOT NULL,
    nom              text NOT NULL,
    email            text NOT NULL UNIQUE,
    telephone        text,
    role             text NOT NULL CHECK (role IN ('apiculteur', 'coordinateur', 'gestionnaire', 'administrateur')),
    cooperative_code text NOT NULL REFERENCES cooperative (code),
    date_adhesion    date NOT NULL,
    consentement_le  timestamptz NOT NULL,
    origine          text NOT NULL DEFAULT 'api',
    cree_le          timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE apiculteur IS 'Donnees personnelles : PostgreSQL uniquement (MongoDB ne connait que auteur_id)';

CREATE TABLE ruche (
    code              text PRIMARY KEY CHECK (code ~ '^RU-[0-9]{4}$'),
    site_code         text NOT NULL REFERENCES site (code),
    cooperative_code  text NOT NULL REFERENCES cooperative (code),
    apiculteur_id     uuid REFERENCES apiculteur (id),
    espece            text NOT NULL,
    actif             boolean NOT NULL DEFAULT true,
    date_installation date,
    tags              text[] NOT NULL DEFAULT '{}',
    position          geography(Point, 4326) NOT NULL,   -- donnée SENSIBLE (vol de ruches)
    origine           text NOT NULL DEFAULT 'api',
    cree_le           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ruche_site_idx     ON ruche (site_code);
CREATE INDEX ruche_position_idx ON ruche USING gist (position);

CREATE TABLE recolte (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ruche_code   text NOT NULL REFERENCES ruche (code),
    date_recolte date NOT NULL,
    quantite_kg  numeric(6, 1) NOT NULL CHECK (quantite_kg > 0 AND quantite_kg <= 200),
    type_miel    text NOT NULL,
    qualite      char(1) NOT NULL CHECK (qualite IN ('A', 'B', 'C')),
    origine      text NOT NULL DEFAULT 'api',
    cree_le      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (ruche_code, date_recolte)                     -- une récolte par ruche et par jour
);
