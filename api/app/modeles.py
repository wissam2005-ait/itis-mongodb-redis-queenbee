"""
Règles de validation de l'API de contrôle (docs/gouvernance.pdf, §3).

Chaque modèle décrit UNE donnée acceptable. Tout ce qui ne respecte pas le
modèle est rejeté :
  - champ obligatoire absent ou mal typé ;
  - valeur hors bornes (humidité 0-100, poids > 0, température -10 à 70 °C) ;
  - valeur non autorisée (état d'inspection, rôle, qualité...) ;
  - champ inconnu (extra="forbid") : rien n'entre en base sans être documenté.
CLE = champs qui identifient la donnée dans le rapport de rejet
(jamais de contenu sensible : ni e-mail, ni texte libre, ni position).
"""

import datetime as dt
from typing import Annotated, ClassVar, Literal, Optional
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

Pays = Literal["Sénégal", "Côte d'Ivoire", "Cameroun"]
Texte = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
CodeSite = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]+-\d{2}$")]
CodeCoop = Annotated[str, StringConstraints(pattern=r"^COOP-\d{2}$")]
CodeRuche = Annotated[str, StringConstraints(pattern=r"^RU-\d{4}$")]
Longitude = Annotated[float, Field(ge=-180, le=180)]
Latitude = Annotated[float, Field(ge=-90, le=90)]
NomPhoto = Annotated[str, StringConstraints(pattern=r"^[\w.-]+\.(jpg|jpeg|png)$")]


class Modele(BaseModel):
    model_config = ConfigDict(extra="forbid")
    CLE: ClassVar[tuple[str, ...]] = ()


class Site(Modele):
    CLE = ("code",)
    code: CodeSite
    nom: Texte
    ville: Texte
    pays: Pays
    longitude: Longitude
    latitude: Latitude


class Cooperative(Modele):
    CLE = ("code",)
    code: CodeCoop
    nom: Texte
    site_code: CodeSite
    pays: Pays
    date_creation: Optional[dt.date] = None


class Apiculteur(Modele):
    CLE = ("id",)                      # l'UUID, jamais l'e-mail
    id: UUID
    prenom: Texte
    nom: Texte
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=120,
                                            pattern=r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$")]
    telephone: Optional[Annotated[str, StringConstraints(max_length=30)]] = None
    role: Literal["apiculteur", "coordinateur", "gestionnaire", "administrateur"]
    cooperative_code: CodeCoop
    date_adhesion: dt.date
    consentement_le: AwareDatetime     # pas de consentement = pas d'enregistrement


class Position(Modele):
    type: Literal["Point"]
    coordinates: tuple[Longitude, Latitude]


class Ruche(Modele):
    CLE = ("code",)
    code: CodeRuche
    site: CodeSite
    cooperative: CodeCoop
    apiculteur_id: Optional[UUID] = None
    espece: Texte
    actif: bool = True
    date_installation: Optional[dt.date] = None
    tags: list[Annotated[str, StringConstraints(max_length=30)]] = Field(default_factory=list, max_length=10)
    position: Position


class Recolte(Modele):
    CLE = ("ruche_code", "date_recolte")
    ruche_code: CodeRuche
    date_recolte: dt.date
    quantite_kg: float = Field(gt=0, le=200)
    type_miel: Texte
    qualite: Literal["A", "B", "C"]


class Observation(Modele):
    type: Literal["couvain", "varroa", "note", "reine", "frelon", "nourrissement"]
    etat: Optional[Annotated[str, StringConstraints(max_length=40)]] = None
    niveau: Optional[int] = Field(None, ge=0, le=10)
    photos: Optional[list[NomPhoto]] = Field(None, max_length=10)
    texte: Optional[Annotated[str, StringConstraints(max_length=1000)]] = None


class Inspection(Modele):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    CLE = ("_id", "ruche_id")
    id: UUID = Field(alias="_id")      # UUID fixé par le client : une saisie renvoyée = même _id
    ruche_id: CodeRuche
    date: AwareDatetime
    etat: Literal["bon", "surveillance", "critique"]
    auteur_id: UUID                    # pseudonyme : aucun nom dans MongoDB
    version: int = Field(1, ge=1)
    observations: list[Observation] = Field(min_length=1, max_length=50)


class Mesure(Modele):
    CLE = ("ruche_id", "date")
    ruche_id: CodeRuche
    date: AwareDatetime
    temperature: float = Field(ge=-10, le=70)      # float : un entier 65 devient 65.0 (fin du mélange int/double)
    humidite: float = Field(ge=0, le=100)
    poids_kg: float = Field(gt=0, le=200)
