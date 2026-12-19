// =====================================================================
// J1-06 · Jeu de test volumineux (QueenBee)
//
// Génère, de façon reproductible :
//   - 400 ruches réparties sur 8 sites dans les 3 pays pilotes ;
//   - 96 mesures par ruche et par jour (une toutes les 15 minutes)
//     pendant 3 jours, soit 400 × 96 × 3 = 115 200 mesures.
//
// Noms de champs : exactement ceux du dépôt
//   hives    : code, site, espece, actif, tags, position (GeoJSON)
//   measures : ruche_id, date, temperature, humidite, poids_kg
// plus un champ de traçabilité « origine » qui identifie les données
// générées (extension documentée, voir J2-09).
//
// Reproductible : générateur pseudo-aléatoire à graine fixe (GRAINE).
// Relançable : supprime d'abord SA génération précédente (filtre sur
// « origine », jamais deleteMany sans filtre), puis régénère.
// Les données importées du dépôt ne sont pas modifiées.
//
// Exécution (depuis la racine du dépôt) :
//   docker exec -i queenbee-mongodb mongosh queenbee --quiet --file /dev/stdin < scripts/generate_measures.js
// =====================================================================

// --- Paramètres --------------------------------------------------------
const GRAINE           = 2026;                                   // même graine = mêmes données
const NB_RUCHES        = 400;
const MESURES_PAR_JOUR = 96;                                     // une toutes les 15 minutes
const NB_JOURS         = 3;
const DEBUT            = new Date("2026-12-01T00:00:00Z");       // avant les mesures du dépôt (16-18/12)
const ORIGINE          = "generateur_j1_06";
const TAILLE_LOT       = 10000;                                  // documents par insertMany

// 8 sites, 3 pays pilotes ; centre du site en [longitude, latitude]
const SITES = [
    { code: "Kolda-03",      pays: "Sénégal",       centre: [-14.95, 12.88] },
    { code: "Dakar-01",      pays: "Sénégal",       centre: [-17.45, 14.69] },
    { code: "Ziguinchor-01", pays: "Sénégal",       centre: [-16.27, 12.58] },
    { code: "Abidjan-02",    pays: "Côte d'Ivoire", centre: [-4.02, 5.35] },
    { code: "Bouake-01",     pays: "Côte d'Ivoire", centre: [-5.03, 7.69] },
    { code: "Douala-01",     pays: "Cameroun",      centre: [9.70, 4.05] },
    { code: "Yaounde-01",    pays: "Cameroun",      centre: [11.52, 3.87] },
    { code: "Bafoussam-01",  pays: "Cameroun",      centre: [10.42, 5.48] }
];
const TAGS = ["colline", "ombre", "soleil", "proche-eau", "foret", "plaine", "savane", "vent", "humide"];

// --- Générateur pseudo-aléatoire reproductible (mulberry32) -------------
function generateur(graine) {
    let a = graine >>> 0;
    return function () {
        a = (a + 0x6D2B79F5) >>> 0;
        let t = a;
        t = Math.imul(t ^ (t >>> 15), t | 1);
        t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
}
const alea = generateur(GRAINE);
const entre = (min, max) => min + (max - min) * alea();
const arrondi = (x, n) => Math.round(x * 10 ** n) / 10 ** n;

function titre(texte) {
    print("\n==================================================================");
    print(" " + texte);
    print("==================================================================");
}

const chrono = Date.now();
titre("J1-06 · Génération du jeu de test (graine " + GRAINE + ")");
print("Paramètres : " + NB_RUCHES + " ruches × " + MESURES_PAR_JOUR + " mesures/jour × " +
      NB_JOURS + " jours = " + (NB_RUCHES * MESURES_PAR_JOUR * NB_JOURS).toLocaleString("fr-FR") + " mesures");
print("Période    : " + DEBUT.toISOString() + " + " + NB_JOURS + " jours");

// --- 1. Nettoyage de la génération précédente (filtre sur origine) -----
titre("1. Suppression de la génération précédente");
const supprRuches  = db.hives.deleteMany({ origine: ORIGINE });
const supprMesures = db.measures.deleteMany({ origine: ORIGINE });
print("Ruches générées supprimées  : " + supprRuches.deletedCount);
print("Mesures générées supprimées : " + supprMesures.deletedCount);
print("Données du dépôt conservées : " + db.hives.countDocuments({ origine: { $exists: false } }) +
      " ruches, " + db.measures.countDocuments({ origine: { $exists: false } }) + " mesures");

// --- 2. Les 400 ruches ---------------------------------------------------
titre("2. Génération des " + NB_RUCHES + " ruches");
const ruches = [];
for (let i = 0; i < NB_RUCHES; i++) {
    const site = SITES[i % SITES.length];                        // 50 ruches par site
    const nbTags = 1 + Math.floor(alea() * 3);
    const tags = [];
    while (tags.length < nbTags) {
        const t = TAGS[Math.floor(alea() * TAGS.length)];
        if (!tags.includes(t)) tags.push(t);
    }
    ruches.push({
        code: "RU-" + String(1001 + i),                          // RU-1001 à RU-1400 : pas de conflit avec le dépôt
        site: site.code,
        espece: alea() < 0.7 ? "Apis mellifera adansonii" : "Apis mellifera",
        actif: alea() < 0.95,
        tags: tags,
        position: {                                              // GeoJSON [longitude, latitude], à ~5 km du centre
            type: "Point",
            coordinates: [arrondi(site.centre[0] + entre(-0.05, 0.05), 5),
                          arrondi(site.centre[1] + entre(-0.05, 0.05), 5)]
        },
        origine: ORIGINE
    });
}
print("Ruches insérées : " + Object.keys(db.hives.insertMany(ruches).insertedIds).length);

// --- 3. Les mesures --------------------------------------------------------
// Modèle réaliste et borné :
//   température du couvain ~35 °C avec un cycle jour/nuit ;
//   humidité 55-70 % ; poids 18-40 kg qui monte le jour (miellée)
//   et baisse légèrement la nuit ; environ 2 % des ruches en stress
//   thermique (température > 38 °C, humidité basse) pour les requêtes.
titre("3. Génération des mesures (lots de " + TAILLE_LOT.toLocaleString("fr-FR") + ")");
const PAS_MS = 24 * 3600 * 1000 / MESURES_PAR_JOUR;              // 15 minutes
const NB_PAS = MESURES_PAR_JOUR * NB_JOURS;
let lot = [];
let inserees = 0;

for (const ruche of ruches) {
    const stress = alea() < 0.02;
    let poids = entre(18, 35);
    const baseTemp = stress ? entre(38, 40) : entre(34, 35.5);
    const baseHum = stress ? entre(40, 50) : entre(58, 68);

    for (let p = 0; p < NB_PAS; p++) {
        const date = new Date(DEBUT.getTime() + p * PAS_MS);
        const heure = date.getUTCHours() + date.getUTCMinutes() / 60;
        const cycle = Math.sin((heure - 8) / 24 * 2 * Math.PI);  // maximum vers 14 h
        poids += cycle > 0 ? entre(0, 0.02) : -entre(0, 0.01);
        lot.push({
            ruche_id: ruche.code,
            date: date,
            temperature: arrondi(baseTemp + 0.6 * cycle + entre(-0.3, 0.3), 1),
            humidite: arrondi(Math.min(100, Math.max(0, baseHum - 4 * cycle + entre(-2, 2))), 1),
            poids_kg: arrondi(poids, 2),
            origine: ORIGINE
        });
        if (lot.length === TAILLE_LOT) {
            inserees += Object.keys(db.measures.insertMany(lot, { ordered: false }).insertedIds).length;
            print("  " + inserees.toLocaleString("fr-FR").padStart(7) + " mesures insérées");
            lot = [];
        }
    }
}
if (lot.length > 0) {
    inserees += Object.keys(db.measures.insertMany(lot, { ordered: false }).insertedIds).length;
    print("  " + inserees.toLocaleString("fr-FR").padStart(7) + " mesures insérées");
}

// --- 4. Comptage et contrôles ---------------------------------------------
titre("4. Comptage et contrôles");
const attendu = NB_RUCHES * MESURES_PAR_JOUR * NB_JOURS;
const generees = db.measures.countDocuments({ origine: ORIGINE });
const rucheIds = db.measures.distinct("ruche_id", { origine: ORIGINE }).length;
const bornes = db.measures.aggregate([
    { $match: { origine: ORIGINE } },
    { $group: { _id: null, debut: { $min: "$date" }, fin: { $max: "$date" },
                tMin: { $min: "$temperature" }, tMax: { $max: "$temperature" },
                hMin: { $min: "$humidite" }, hMax: { $max: "$humidite" },
                pMin: { $min: "$poids_kg" }, pMax: { $max: "$poids_kg" } } }
]).next();
const champs = Object.keys(db.measures.findOne({ origine: ORIGINE }, { _id: 0 })).join(", ");

print("Mesures générées           : " + generees.toLocaleString("fr-FR") + " (attendu " +
      attendu.toLocaleString("fr-FR") + ")");
print("Ruches distinctes mesurées : " + rucheIds);
print("Période couverte           : " + bornes.debut.toISOString() + " -> " + bornes.fin.toISOString());
print("Température (°C)           : " + bornes.tMin + " à " + bornes.tMax);
print("Humidité (%)               : " + bornes.hMin + " à " + bornes.hMax);
print("Poids (kg)                 : " + bornes.pMin + " à " + bornes.pMax);
print("Champs d'une mesure        : " + champs);

print("\nRépartition par site (ruches générées) :");
db.hives.aggregate([
    { $match: { origine: ORIGINE } },
    { $group: { _id: "$site", ruches: { $sum: 1 } } },
    { $sort: { _id: 1 } }
]).forEach(s => print("  " + s._id.padEnd(14) + " : " + s.ruches + " ruches"));

print("\nTotal en base : " + db.hives.countDocuments().toLocaleString("fr-FR") + " ruches, " +
      db.measures.countDocuments().toLocaleString("fr-FR") + " mesures");
print("Durée : " + ((Date.now() - chrono) / 1000).toFixed(1) + " s");
print("\nRésultat : " + (generees === attendu && rucheIds === NB_RUCHES ? "GENERATION REUSSIE" : "ECHEC"));
