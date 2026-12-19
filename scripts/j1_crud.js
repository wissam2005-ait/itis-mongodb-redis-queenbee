// =====================================================================
// J1-02 · Prise en main de MongoDB (QueenBee)
//
// 1. Créer trois ruches aux caractéristiques différentes.
// 2. Cycle complet sur une inspection : créer, consulter, modifier
//    l'état, supprimer (deleteOne avec un filtre sur _id, jamais
//    deleteMany sans filtre).
//
// Noms de champs : ceux du dépôt (code, site, ruche_id, date, etat...).
//
// Exécution (depuis la racine du dépôt) :
//   docker exec -i queenbee-mongodb mongosh queenbee --quiet --file /dev/stdin < scripts/j1_crud.js
//
// Le script peut être relancé : une ruche déjà présente n'est pas
// recréée, et l'inspection de test est supprimée à la fin du cycle.
// =====================================================================

function titre(texte) {
    print("\n==================================================");
    print(" " + texte);
    print("==================================================");
}

// ---------------------------------------------------------------------
// 1. CREATE · trois ruches aux caractéristiques différentes
//    - pays et sites différents (Cameroun, Sénégal, Côte d'Ivoire)
//    - espèce, statut actif/inactif, tags et position différents
//    - position au format GeoJSON : [longitude, latitude]
// ---------------------------------------------------------------------
titre("1. Création de trois ruches (insertOne)");

const nouvellesRuches = [
    {
        code: "RU-0401",
        site: "Douala-01",
        espece: "Apis mellifera adansonii",
        actif: true,
        tags: ["foret", "humide"],
        position: { type: "Point", coordinates: [9.70, 4.05] }
    },
    {
        code: "RU-0402",
        site: "Kolda-03",
        espece: "Apis mellifera",
        actif: false,                       // ruche inactive (en hivernage)
        tags: ["colline", "vent", "hivernage"],
        position: { type: "Point", coordinates: [-14.96, 12.87] }
    },
    {
        code: "RU-0403",
        site: "Abidjan-02",
        espece: "Apis mellifera scutellata",
        actif: true,
        tags: ["savane"],
        position: { type: "Point", coordinates: [-4.02, 5.35] }
    }
];

for (const ruche of nouvellesRuches) {
    if (db.hives.findOne({ code: ruche.code })) {
        print("Ruche " + ruche.code + " déjà présente : non recréée.");
        continue;
    }
    const res = db.hives.insertOne(ruche);
    print("Ruche " + ruche.code + " créée, _id = " + res.insertedId);
}

titre("Consultation des trois ruches (find + projection + tri)");
db.hives.find(
    { code: { $in: ["RU-0401", "RU-0402", "RU-0403"] } },
    { _id: 0, code: 1, site: 1, espece: 1, actif: 1, tags: 1 }
).sort({ code: 1 }).forEach(printjson);

// ---------------------------------------------------------------------
// 2. CREATE · une inspection de la ruche RU-0401
//    Observations imbriquées, comme dans data/inspections.json
// ---------------------------------------------------------------------
titre("2. CREATE · nouvelle inspection (insertOne)");

const creation = db.inspections.insertOne({
    ruche_id: "RU-0401",
    date: new Date(),
    etat: "bon",
    observations: [
        { type: "couvain", etat: "compact" },
        { type: "varroa", niveau: 1, photos: ["varroa_0401.jpg"] },
        { type: "note", texte: "Premiere inspection de la ruche RU-0401." }
    ]
});
const inspectionId = creation.insertedId;
print("acknowledged = " + creation.acknowledged);
print("Inspection créée, _id = " + inspectionId);

// ---------------------------------------------------------------------
// 3. READ · consulter l'inspection créée (filtre sur _id)
// ---------------------------------------------------------------------
titre("3. READ · consultation de l'inspection (findOne)");
printjson(db.inspections.findOne({ _id: inspectionId }));

// ---------------------------------------------------------------------
// 4. UPDATE · modifier l'état de l'inspection ($set sur un seul document)
// ---------------------------------------------------------------------
titre("4. UPDATE · état « bon » -> « surveillance » (updateOne + $set)");

const maj = db.inspections.updateOne(
    { _id: inspectionId },
    { $set: { etat: "surveillance" } }
);
print("matchedCount = " + maj.matchedCount + ", modifiedCount = " + maj.modifiedCount);
print("État après modification : " +
      db.inspections.findOne({ _id: inspectionId }, { etat: 1 }).etat);

// ---------------------------------------------------------------------
// 5. DELETE · supprimer uniquement cette inspection
//    deleteOne avec un filtre précis sur _id : jamais deleteMany({})
// ---------------------------------------------------------------------
titre("5. DELETE · suppression de l'inspection (deleteOne sur _id)");

const suppression = db.inspections.deleteOne({ _id: inspectionId });
print("deletedCount = " + suppression.deletedCount);

const restant = db.inspections.countDocuments({ _id: inspectionId });
print("Inspection encore présente ? " + (restant === 0 ? "non" : "oui"));

// ---------------------------------------------------------------------
// Bilan
// ---------------------------------------------------------------------
titre("Bilan");
print("Ruches J1-02 en base : " +
      db.hives.countDocuments({ code: { $in: ["RU-0401", "RU-0402", "RU-0403"] } }) + " / 3");
print("Cycle CRUD de l'inspection : " +
      (maj.modifiedCount === 1 && suppression.deletedCount === 1 && restant === 0
          ? "REUSSI" : "ECHEC"));
