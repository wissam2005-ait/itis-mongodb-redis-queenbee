// =====================================================================
// J1-08 · Catalogue des données (gouvernance, axe 1) – QueenBee
//
// Inspecte les collections hives, inspections et measures et affiche,
// pour chaque champ (y compris les sous-champs et les éléments de
// tableaux) : le type BSON réel, le taux de présence, un exemple et
// le niveau de sensibilité défini dans docs/dictionnaire.md.
//
// Contrôle de gouvernance : signale tout champ présent en base mais
// absent du dictionnaire (« NON DOCUMENTE »), et tout champ documenté
// mais absent des données.
//
// Lecture seule. L'analyse est faite côté serveur (agrégation), elle
// porte sur tous les documents, y compris les 115 200 mesures générées.
//
// Exécution (depuis la racine du dépôt) :
//   docker exec -i queenbee-mongodb mongosh queenbee --quiet --file /dev/stdin < mongo/dictionnaire_j1.js
// =====================================================================

// Niveaux de sensibilité : Public < Interne < Sensible < Personnel
// (même référentiel que docs/dictionnaire.md)
const DICTIONNAIRE = {
    hives: {
        "_id": "Interne", "code": "Interne", "site": "Interne", "espece": "Public", "actif": "Interne",
        "tags": "Interne", "tags[]": "Interne",
        "position": "Sensible", "position.type": "Sensible",
        "position.coordinates": "Sensible", "position.coordinates[]": "Sensible",
        "reine": "Interne", "origine": "Interne"
    },
    inspections: {
        "_id": "Interne", "ruche_id": "Interne", "date": "Interne", "etat": "Interne",
        "observations": "Interne", "observations[].type": "Interne", "observations[].etat": "Interne",
        "observations[].niveau": "Interne", "observations[].photos": "Sensible",
        "observations[].photos[]": "Sensible", "observations[].texte": "Sensible"
    },
    measures: {
        "_id": "Interne", "ruche_id": "Interne", "date": "Interne", "temperature": "Interne",
        "humidite": "Interne", "poids_kg": "Interne", "origine": "Interne"
    }
};

function apercu(v) {
    if (v === null || v === undefined) return String(v);
    if (v instanceof Date) return v.toISOString().slice(0, 16) + "Z";
    if (v._bsontype === "ObjectId" || v._bsontype === "ObjectID") return "ObjectId(…" + v.toHexString().slice(-6) + ")";
    let s = typeof v === "object" ? JSON.stringify(v) : String(v);
    return s.length > 26 ? s.slice(0, 25) + "…" : s;
}

// Analyse récursive : prefixe = étapes d'agrégation qui amènent au
// niveau voulu, expr = l'objet à décomposer à ce niveau
function analyser(coll, chemin, prefixe, expr, resultats) {
    const lignes = db.getCollection(coll).aggregate([
        ...prefixe,
        { $project: { _id: 0, kv: { $objectToArray: expr } } },
        { $unwind: "$kv" },
        { $group: { _id: "$kv.k", types: { $addToSet: { $type: "$kv.v" } },
                    n: { $sum: 1 }, exemple: { $first: "$kv.v" } } },
        { $sort: { _id: 1 } }
    ], { allowDiskUse: true }).toArray();

    for (const l of lignes) {
        const nom = chemin ? chemin + (chemin.endsWith("[]") ? "." : ".") + l._id : l._id;
        const champ = l._id;
        const acces = (expr === "$$ROOT" ? "" : expr.slice(1) + ".") + champ;   // chemin pour l'agrégation
        resultats.push({ champ: nom, types: l.types.sort().join(", "), n: l.n, exemple: l.exemple, niveau: chemin ? 1 : 0 });

        if (l.types.includes("object")) {
            analyser(coll, nom, [...prefixe, { $match: { [acces]: { $type: "object" } } }], "$" + acces, resultats);
        }
        if (l.types.includes("array")) {
            const elements = db.getCollection(coll).aggregate([
                ...prefixe, { $unwind: "$" + acces },
                { $group: { _id: null, types: { $addToSet: { $type: "$" + acces } }, n: { $sum: 1 },
                            exemple: { $first: "$" + acces } } }
            ], { allowDiskUse: true }).toArray()[0];
            if (!elements) continue;
            const types = elements.types.sort();
            if (types.includes("object")) {
                analyser(coll, nom + "[]", [...prefixe, { $unwind: "$" + acces }], "$" + acces, resultats);
            } else {
                resultats.push({ champ: nom + "[]", types: types.join(", "), n: elements.n,
                                 exemple: elements.exemple, niveau: 1, elements: true });
            }
        }
    }
}

let nonDocumentes = 0, absents = 0;

for (const coll of ["hives", "inspections", "measures"]) {
    const total = db.getCollection(coll).countDocuments();
    const resultats = [];
    analyser(coll, "", [], "$$ROOT", resultats);

    print("\n==================================================================================================");
    print(" Collection " + coll + " : " + total.toLocaleString("fr-FR") + " documents");
    print("==================================================================================================");
    print("Champ                        | Type BSON     | Présence                | Exemple                    | Sensibilité");
    print("-----------------------------|---------------|-------------------------|----------------------------|------------");
    const vus = new Set();
    for (const r of resultats) {
        // Dans un tableau de sous-documents, le chemin s'écrit observations[].type
        const cle = r.champ;
        vus.add(cle);
        const niveau = DICTIONNAIRE[coll][cle];
        if (!niveau) nonDocumentes++;
        const presence = r.elements || r.niveau
            ? r.n.toLocaleString("fr-FR") + " valeurs"
            : r.n.toLocaleString("fr-FR") + "/" + total.toLocaleString("fr-FR") +
              " (" + (100 * r.n / total < 1 ? (100 * r.n / total).toFixed(1) : Math.round(100 * r.n / total)) + " %)";
        print(cle.padEnd(29) + "| " + r.types.padEnd(14) + "| " + presence.padEnd(24) + "| " +
              apercu(r.exemple).padEnd(27) + "| " + (niveau || "NON DOCUMENTE"));
    }
    for (const cle of Object.keys(DICTIONNAIRE[coll])) {
        if (!vus.has(cle)) { absents++; print(cle.padEnd(29) + "| documenté mais absent des données"); }
    }
}

print("\n==================================================================================================");
print(" Contrôle de gouvernance");
print("==================================================================================================");
print("Champs présents en base mais non documentés : " + nonDocumentes);
print("Champs documentés mais absents des données  : " + absents);
print("Résultat : " + (nonDocumentes === 0 && absents === 0
    ? "DICTIONNAIRE A JOUR" : "DICTIONNAIRE A METTRE A JOUR"));
