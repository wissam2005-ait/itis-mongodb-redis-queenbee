// =====================================================================
// J1-07 · Index mesurés (QueenBee)
//
// Protocole avant / après avec explain("executionStats") sur le jeu
// volumineux de J1-06 (115 200 mesures générées) :
//   1. sans index : parcours complet (COLLSCAN)
//   2. création de l'index composé { ruche_id: 1, date: -1 }
//   3. nouvelle mesure avec l'index (IXSCAN)
//   4. contre-exemple : l'index ne sert pas sans son préfixe (ruche_id)
// puis :
//   5. index géospatial 2dsphere sur hives.position + recherche $near
//   6. index texte sur inspections.observations.texte + recherche $text
//
// Pour chaque requête : stage gagnant, clés examinées, documents
// examinés, documents retournés, temps (médiane de 5 exécutions).
//
// Relançable : le script supprime d'abord les index qu'il crée (et
// uniquement ceux-là), puis les recrée. Les index restent en place à
// la fin, pour la suite du TP.
//
// Prérequis : scripts/generate_measures.js (J1-06).
//
// Exécution (depuis la racine du dépôt) :
//   docker exec -i queenbee-mongodb mongosh queenbee --quiet --file /dev/stdin < mongo/index_j1.js
// =====================================================================

const REPETITIONS = 5;
const INDEX_MESURES = { ruche_id: 1, date: -1 };
const NOM_INDEX_MESURES = "ruche_id_1_date_-1";

function titre(texte) {
    print("\n==================================================================");
    print(" " + texte);
    print("==================================================================");
}

// Enchaînement des stages du plan gagnant, ex. « FETCH > IXSCAN »
function stages(plan) {
    const noeud = plan.queryPlan || plan;          // plan SBE (MongoDB 7) ou classique
    const liste = [];
    (function parcourir(n) {
        if (!n) return;
        liste.push(n.stage);
        if (n.inputStage) parcourir(n.inputStage);
        if (n.inputStages) n.inputStages.forEach(parcourir);
    })(noeud);
    // $near parcourt des anneaux de distance successifs : le même couple
    // FETCH > IXSCAN se répète, on l'affiche une seule fois avec son nombre
    const uniques = liste.filter((s, i) => liste.indexOf(s) === i);
    const nbIxscan = liste.filter(s => s === "IXSCAN").length;
    return uniques.join(" > ") + (nbIxscan > 1 ? " (x" + nbIxscan + " passes)" : "");
}

// Message d'erreur MongoDB réduit à sa cause
function cause(e) {
    const m = e.message.match(/unable to find index for \$geoNear query|text index required for \$text query/);
    return m ? m[0] : e.message;
}

function mediane(valeurs) {
    const v = [...valeurs].sort((a, b) => a - b);
    return v[Math.floor(v.length / 2)];
}

// Exécute explain("executionStats") plusieurs fois et résume
function mesurer(libelle, curseurFn) {
    const temps = [];
    let ex = null;
    for (let i = 0; i < REPETITIONS; i++) {
        ex = curseurFn().explain("executionStats");
        temps.push(ex.executionStats.executionTimeMillis);
    }
    // executionTimeMillis est arrondi à la milliseconde : on mesure aussi
    // le temps réel d'exécution complète (toArray), moyenne de 20 passages
    curseurFn().toArray();                         // passage de chauffe (cache)
    const debut = performance.now();
    for (let i = 0; i < 20; i++) curseurFn().toArray();
    const reel = (performance.now() - debut) / 20;

    const r = {
        libelle: libelle,
        stage: stages(ex.queryPlanner.winningPlan),
        cles: ex.executionStats.totalKeysExamined,
        docs: ex.executionStats.totalDocsExamined,
        retournes: ex.executionStats.nReturned,
        temps: mediane(temps),
        reel: reel
    };
    print(libelle);
    print("  stage               : " + r.stage);
    print("  clés examinées      : " + r.cles.toLocaleString("fr-FR"));
    print("  documents examinés  : " + r.docs.toLocaleString("fr-FR"));
    print("  documents retournés : " + r.retournes.toLocaleString("fr-FR"));
    print("  executionTimeMillis : " + r.temps + " ms (médiane de " + REPETITIONS + " : " + temps.join(", ") + ")");
    print("  temps réel          : " + r.reel.toFixed(2) + " ms (moyenne de 20 exécutions complètes)");
    return r;
}

function supprimerIndex(collection, nom) {
    if (collection.getIndexes().some(i => i.name === nom)) {
        collection.dropIndex(nom);
        print("Index supprimé : " + collection.getName() + "." + nom);
    }
}

// Requêtes du protocole
const RUCHE = "RU-1234";
const DEPUIS = ISODate("2026-12-03T00:00:00Z");
const q1 = () => db.measures.find({ ruche_id: RUCHE });
const q2 = () => db.measures.find({ ruche_id: RUCHE, date: { $gte: DEPUIS } }).sort({ date: -1 });
const q3 = () => db.measures.find({ date: { $gte: ISODate("2026-12-03T23:00:00Z") } });

titre("J1-07 · Index mesurés sur " + db.measures.countDocuments().toLocaleString("fr-FR") + " mesures");
print("Q1 : find({ ruche_id: \"" + RUCHE + "\" })");
print("Q2 : find({ ruche_id: \"" + RUCHE + "\", date: { $gte: 2026-12-03 } }).sort({ date: -1 })");
print("Q3 : find({ date: { $gte: 2026-12-03T23:00 } })   (sans ruche_id : contre-exemple)");

// ---------------------------------------------------------------------
// Étape 1 · sans index (seul l'index _id existe)
// ---------------------------------------------------------------------
titre("Étape 1 · AVANT : sans index sur ruche_id / date");
supprimerIndex(db.measures, NOM_INDEX_MESURES);
print("Index présents : " + db.measures.getIndexes().map(i => i.name).join(", ") + "\n");
const avant1 = mesurer("Q1 avant", q1);
const avant2 = mesurer("Q2 avant", q2);

// ---------------------------------------------------------------------
// Étape 2 · création de l'index composé (règle ESR : égalité, tri, plage)
// ---------------------------------------------------------------------
titre("Étape 2 · création de l'index { ruche_id: 1, date: -1 }");
const t0 = Date.now();
db.measures.createIndex(INDEX_MESURES);
print("Index créé en " + (Date.now() - t0) + " ms");
const tailles = db.measures.stats().indexSizes;
print("Taille de l'index : " + (tailles[NOM_INDEX_MESURES] / 1024 / 1024).toFixed(2) + " Mo" +
      " (index _id : " + (tailles["_id_"] / 1024 / 1024).toFixed(2) + " Mo)");

// ---------------------------------------------------------------------
// Étape 3 · APRÈS : nouvelle mesure avec l'index
// ---------------------------------------------------------------------
titre("Étape 3 · APRÈS : avec l'index { ruche_id: 1, date: -1 }");
const apres1 = mesurer("Q1 après", q1);
const apres2 = mesurer("Q2 après", q2);

// ---------------------------------------------------------------------
// Étape 4 · contre-exemple : sans le préfixe ruche_id, l'index ne sert pas
// ---------------------------------------------------------------------
titre("Étape 4 · contre-exemple : filtre sur date seule");
const contre = mesurer("Q3 (date seule, index présent)", q3);

// ---------------------------------------------------------------------
// Tableau récapitulatif
// ---------------------------------------------------------------------
titre("Récapitulatif avant / après");
print("Requête  | Stage            | Clés examinées | Docs examinés | Docs retournés | executionTimeMillis | Temps réel");
print("---------|------------------|----------------|---------------|----------------|---------------------|-----------");
for (const r of [avant1, apres1, avant2, apres2, contre]) {
    print(r.libelle.split(" (")[0].padEnd(9) + "| " + r.stage.padEnd(17) + "| " +
          r.cles.toLocaleString("fr-FR").padEnd(15) + "| " + r.docs.toLocaleString("fr-FR").padEnd(14) + "| " +
          r.retournes.toLocaleString("fr-FR").padEnd(15) + "| " + (r.temps + " ms").padEnd(20) + "| " +
          r.reel.toFixed(2) + " ms");
}
print("\nQ1 : documents examinés divisés par " + Math.round(avant1.docs / apres1.docs) +
      " (" + avant1.docs.toLocaleString("fr-FR") + " -> " + apres1.docs + "), temps réel divisé par " +
      Math.round(avant1.reel / apres1.reel));
print("Q2 : documents examinés divisés par " + Math.round(avant2.docs / apres2.docs) +
      " (" + avant2.docs.toLocaleString("fr-FR") + " -> " + apres2.docs + "), temps réel divisé par " +
      Math.round(avant2.reel / apres2.reel) + ", tri sans étape SORT");

// ---------------------------------------------------------------------
// Étape 5 · index géospatial 2dsphere + $near
// ---------------------------------------------------------------------
titre("Étape 5 · index 2dsphere sur hives.position + recherche $near");
const POINT = { type: "Point", coordinates: [-14.95, 12.88] };       // centre du site Kolda-03
const near = () => db.hives.find({ position: { $near: { $geometry: POINT, $maxDistance: 5000 } } });

supprimerIndex(db.hives, "position_2dsphere");
try {
    near().toArray();
    print("Sans index : la recherche a fonctionné (inattendu)");
} catch (e) {
    print("Sans index : ERREUR attendue -> " + cause(e));
}
db.hives.createIndex({ position: "2dsphere" });
print("Index créé : hives.position_2dsphere\n");
const geo = mesurer("$near à 5 km du centre de Kolda-03 [-14.95, 12.88]", near);
print("Ruches trouvées, de la plus proche à la plus lointaine : " +
      near().limit(8).toArray().map(h => h.code).join(", ") + (geo.retournes > 8 ? ", ..." : ""));

// ---------------------------------------------------------------------
// Étape 6 · index texte sur observations.texte + $text
// ---------------------------------------------------------------------
titre("Étape 6 · index texte sur inspections.observations.texte + $text");
const texte = () => db.inspections.find({ $text: { $search: "frelon" } });

db.inspections.getIndexes().filter(i => i.textIndexVersion)        // une seule collection = un seul index texte
    .forEach(i => supprimerIndex(db.inspections, i.name));
try {
    texte().toArray();
    print("Sans index : la recherche a fonctionné (inattendu)");
} catch (e) {
    print("Sans index : ERREUR attendue -> " + cause(e));
}
db.inspections.createIndex({ "observations.texte": "text" }, { default_language: "french" });
print("Index créé : inspections.observations.texte_text (langue : french)\n");
const txt = mesurer("$text : « frelon »", texte);
texte().forEach(d => print("  -> " + d.ruche_id + " : " +
    d.observations.find(o => o.type === "note").texte));

titre("Index en place à la fin du script");
for (const c of ["measures", "hives", "inspections"]) {
    print(c.padEnd(12) + ": " + db.getCollection(c).getIndexes().map(i => i.name).join(", "));
}
