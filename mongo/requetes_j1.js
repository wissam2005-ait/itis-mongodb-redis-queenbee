// =====================================================================
// J1-03 · Requêtes MongoDB commentées (QueenBee)
//
// Au moins cinq requêtes :
//   1. Comparaison                      ($gt, $lt, ET implicite)
//   2. Appartenance et logique          ($in, $or)
//   3. Tableau imbriqué                 ($elemMatch)
//   4. Projection, tri et limite        (find + projection, sort, limit)
//   5. { x: null } comparé à $exists    (null, $exists, $type)
//
// Noms de champs : ceux du dépôt (ruche_id, date, temperature,
// humidite, poids_kg, etat, observations...).
//
// Exécution (depuis la racine du dépôt) :
//   docker exec -i queenbee-mongodb mongosh queenbee --quiet --file /dev/stdin < mongo/requetes_j1.js
//
// Prérequis : données importées (scripts/import_data.sh) et ruches de
// test RU-0401 à RU-0403 créées par scripts/j1_crud.js (J1-02).
// =====================================================================

// --- Affichage ---------------------------------------------------------

function titre(texte) {
    print("\n==================================================================");
    print(" " + texte);
    print("==================================================================");
}

// Affiche un document sur une ligne : champ = valeur (dates lisibles)
function ligne(doc) {
    return Object.entries(doc).map(([champ, valeur]) => {
        if (valeur instanceof Date) valeur = valeur.toISOString().slice(0, 16).replace("T", " ");
        else if (typeof valeur === "object" && valeur !== null) valeur = JSON.stringify(valeur);
        return champ + " = " + valeur;
    }).join(" | ");
}

// Affiche le filtre, le nombre de résultats et chaque document
function resultat(filtre, documents) {
    print("Filtre   : " + JSON.stringify(filtre));
    print("Résultat : " + documents.length + " document(s)");
    documents.forEach(d => print("  - " + ligne(d)));
}


// =====================================================================
// REQUÊTE 1 · Comparaison
// Mesures anormales : température > 36 °C ET humidité < 60 %.
// Deux conditions sur deux champs dans le même filtre forment un ET
// implicite (pas besoin de $and). $gt et $lt sont stricts :
// la mesure à 36.2 °C est exclue car son humidité vaut 61 %.
// =====================================================================
titre("1. Comparaison : temperature > 36 ET humidite < 60 (measures)");

const filtre1 = { temperature: { $gt: 36 }, humidite: { $lt: 60 } };
resultat(filtre1,
    db.measures.find(filtre1, { _id: 0, ruche_id: 1, date: 1, temperature: 1, humidite: 1 })
        .sort({ date: 1 }).toArray());
print("Lecture : seule la ruche RU-0202 a chaud et sec en même temps (stress de la colonie).");


// =====================================================================
// REQUÊTE 2a · Appartenance avec $in
// Ruches situées sur l'un des sites de la liste.
// $in remplace plusieurs égalités sur le même champ reliées par OU.
// =====================================================================
titre("2a. Appartenance : site dans [Kolda-03, Dakar-01] (hives)");

const filtre2a = { site: { $in: ["Kolda-03", "Dakar-01"] } };
resultat(filtre2a,
    db.hives.find(filtre2a, { _id: 0, code: 1, site: 1, actif: 1 })
        .sort({ site: 1, code: 1 }).toArray());


// =====================================================================
// REQUÊTE 2b · Logique avec $or
// Inspections à risque : état « critique » OU niveau de varroa >= 5.
// $or relie des conditions portant sur des champs différents,
// ce que $in ne sait pas faire.
// =====================================================================
titre("2b. Logique : etat = critique OU varroa >= 5 (inspections)");

const filtre2b = { $or: [
    { etat: "critique" },
    { "observations.niveau": { $gte: 5 } }
] };
resultat(filtre2b,
    db.inspections.find(filtre2b, { _id: 0, ruche_id: 1, date: 1, etat: 1 })
        .sort({ date: 1 }).toArray());
print("Lecture : RU-0202 sort par les deux conditions, RU-0143 seulement par le varroa (niveau 5).");


// =====================================================================
// REQUÊTE 3 · Tableau imbriqué avec $elemMatch
// observations est un tableau de sous-documents. $elemMatch impose que
// TOUTES les conditions soient vraies sur LE MÊME élément du tableau.
// =====================================================================
titre("3. Tableau imbriqué : observation varroa avec niveau >= 5 ($elemMatch)");

const filtre3 = { observations: { $elemMatch: { type: "varroa", niveau: { $gte: 5 } } } };
resultat(filtre3,
    db.inspections.find(filtre3, { _id: 0, ruche_id: 1, etat: 1, "observations.type": 1, "observations.niveau": 1 })
        .sort({ ruche_id: 1 }).toArray());

// Piège : sans $elemMatch, chaque condition peut être vraie sur un
// élément DIFFÉRENT du tableau. On cherche ici une observation de type
// « note » avec un niveau >= 5 : aucune note n'a de niveau, donc la
// bonne réponse est 0. La notation pointée répond pourtant 2, car
// la note et le varroa niveau >= 5 sont deux éléments distincts.
print("\nPiège sans $elemMatch : une observation « note » avec niveau >= 5 ?");
const sansElemMatch = { "observations.type": "note", "observations.niveau": { $gte: 5 } };
const avecElemMatch = { observations: { $elemMatch: { type: "note", niveau: { $gte: 5 } } } };
print("  Notation pointée : " + JSON.stringify(sansElemMatch) +
      "  -> " + db.inspections.countDocuments(sansElemMatch) + " document(s) (faux positifs)");
print("  Avec $elemMatch  : " + JSON.stringify(avecElemMatch) +
      "  -> " + db.inspections.countDocuments(avecElemMatch) + " document(s) (correct)");


// =====================================================================
// REQUÊTE 4 · Projection, tri et limite
// Les 3 mesures les plus chaudes :
//   - projection : seulement ruche_id, date et temperature (_id masqué)
//   - sort({ temperature: -1 }) : ordre décroissant
//   - limit(3) : les trois premières seulement
// =====================================================================
titre("4. Projection + tri + limite : les 3 mesures les plus chaudes (measures)");

const projection4 = { _id: 0, ruche_id: 1, date: 1, temperature: 1 };
print("Projection : " + JSON.stringify(projection4) + "   Tri : {\"temperature\":-1}   Limite : 3");
db.measures.find({}, projection4)
    .sort({ temperature: -1 })
    .limit(3)
    .toArray()
    .forEach((d, i) => print("  " + (i + 1) + ". " + ligne(d)));


// =====================================================================
// REQUÊTE 5 · Différence entre { x: null } et $exists
//
// Préparation : le champ « reine » (année de la reine) n'existe dans
// aucune ruche importée. Sur deux ruches de test de J1-02, on le
// renseigne pour avoir les trois cas :
//   RU-0401 : reine = 2026   (valeur connue)
//   RU-0402 : reine = null   (champ présent, valeur inconnue)
//   autres  : champ absent
// updateOne avec $set : relançable sans effet de bord.
// =====================================================================
titre("5. { reine: null } comparé à $exists (hives)");

const prep1 = db.hives.updateOne({ code: "RU-0401" }, { $set: { reine: 2026 } });
const prep2 = db.hives.updateOne({ code: "RU-0402" }, { $set: { reine: null } });
if (prep1.matchedCount === 0 || prep2.matchedCount === 0) {
    print("ATTENTION : lancer d'abord scripts/j1_crud.js (ruches RU-0401 et RU-0402).");
}
print("Préparation : RU-0401 -> reine = 2026, RU-0402 -> reine = null, autres ruches : champ absent\n");

const projection5 = { _id: 0, code: 1, reine: 1 };
const cas = [
    [{ reine: null },               "null OU absent"],
    [{ reine: { $exists: false } }, "absent uniquement"],
    [{ reine: { $exists: true } },  "présent, même à null"],
    [{ reine: { $type: "null" } },  "présent ET égal à null"]
];
for (const [filtre, sens] of cas) {
    const docs = db.hives.find(filtre, projection5).sort({ code: 1 }).toArray();
    print(JSON.stringify(filtre).padEnd(28) + " -> " + String(docs.length).padStart(2) +
          " ruche(s)  (" + sens + ") : " + docs.map(d => d.code).join(", "));
}
print("\nLecture : { reine: null } renvoie la ruche à null ET toutes celles sans le champ.");
print("Pour n'avoir que les absents : $exists: false. Que les null : $type: \"null\".");

titre("Fin des requêtes J1-03");
