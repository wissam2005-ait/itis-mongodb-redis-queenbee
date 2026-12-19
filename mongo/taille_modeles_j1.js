// =====================================================================
// J1-05 · Taille des documents selon le modèle choisi (QueenBee)
//
// Mesure la taille BSON réelle (bsonsize) :
//   - d'une inspection avec ses observations imbriquées ;
//   - d'une mesure selon les trois modèles du cours :
//       A. un document par mesure (modèle retenu)
//       B. regroupement horaire  (4 mesures par heure à 1 mesure / 15 min)
//       C. regroupement journalier (96 mesures par jour)
// puis extrapole le volume à 400 ruches pendant un an.
//
// Lecture seule : aucun document n'est créé ni modifié.
//
// Exécution (depuis la racine du dépôt) :
//   docker exec -i queenbee-mongodb mongosh queenbee --quiet --file /dev/stdin < mongo/taille_modeles_j1.js
// =====================================================================

const RUCHES = 400;
const MESURES_PAR_JOUR = 96;           // une mesure toutes les 15 minutes
const LIMITE = 16 * 1024 * 1024;       // taille maximale d'un document MongoDB

function ko(octets) { return (octets / 1024).toFixed(1) + " Ko"; }
function go(octets) { return (octets / 1024 / 1024 / 1024).toFixed(2) + " Go"; }

print("\n==================================================================");
print(" Taille d'une inspection (observations imbriquées)");
print("==================================================================");
const inspection = db.inspections.findOne({ ruche_id: "RU-0143" });
print("Inspection RU-0143 : " + inspection.observations.length + " observations, " +
      bsonsize(inspection) + " octets");

print("\n==================================================================");
print(" Taille d'une mesure selon le modèle");
print("==================================================================");

// Modèle A : le document tel qu'il est stocké dans measures
const mesure = db.measures.findOne({}, { _id: 1, ruche_id: 1, date: 1, temperature: 1, humidite: 1, poids_kg: 1 });
const tailleA = bsonsize(mesure);

// Élément d'un tableau de regroupement : la ruche et l'heure sont
// portées une seule fois par le document parent
const element = { date: mesure.date, temperature: mesure.temperature,
                  humidite: mesure.humidite, poids_kg: mesure.poids_kg };

function seau(nb, champ) {
    const doc = { _id: new ObjectId(), ruche_id: mesure.ruche_id, nb_mesures: nb, mesures: [] };
    doc[champ] = mesure.date;
    for (let i = 0; i < nb; i++) doc.mesures.push(element);
    return doc;
}
const tailleB = bsonsize(seau(4, "heure"));
const tailleC = bsonsize(seau(MESURES_PAR_JOUR, "jour"));

const modeles = [
    ["A. 1 document par mesure", tailleA, 1],
    ["B. regroupement horaire", tailleB, 4],
    ["C. regroupement journalier", tailleC, MESURES_PAR_JOUR]
];

print("Modèle                        | Taille d'un doc | Mesures/doc | Docs par an (400 ruches) | Volume par an | % de 16 Mo");
print("------------------------------|-----------------|-------------|--------------------------|---------------|-----------");
for (const [nom, taille, parDoc] of modeles) {
    const docsParAn = RUCHES * MESURES_PAR_JOUR * 365 / parDoc;
    print(nom.padEnd(30) + "| " + (taille + " o").padEnd(16) + "| " + String(parDoc).padEnd(12) +
          "| " + docsParAn.toLocaleString("fr-FR").padEnd(25) + "| " + go(docsParAn * taille).padEnd(14) +
          "| " + (100 * taille / LIMITE).toFixed(3) + " %");
}

print("\nLecture :");
print("- Tous les modèles restent très loin de 16 Mo : la taille est bornée par construction");
print("  (au plus 96 éléments par jour et par ruche pour le modèle C, " + ko(tailleC) + ").");
print("- Le regroupement économise de la place (ruche_id et _id ne sont pas répétés),");
print("  mais complique l'écriture ($push dans un document existant) et la saisie idempotente.");
