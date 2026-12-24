"use strict";
/*
 * Mitoyen — demander un document au syndic (outil gratuit, sans compte).
 * Tout se passe dans le navigateur : rien n'est envoyé ni enregistré.
 *
 * Textes (à revérifier sur Légifrance avant toute modification) :
 * - conseil syndical : loi du 10 juillet 1965, art. 21 (accès à toute pièce ; à défaut de
 *   transmission dans le délai d'un mois, pénalités par jour de retard imputées sur la
 *   rémunération forfaitaire du syndic, déduites lors de l'arrêté des comptes) ; montant
 *   minimal 15 € par jour (décret n° 2019-503 du 23 mai 2019, puis décret n° 2020-1229).
 * - copropriétaire : espace en ligne sécurisé du syndic professionnel (loi 1965 art. 18,
 *   décret n° 2019-502 du 23 mai 2019) ; fiche synthétique (art. 8-2), pénalité de 15 € par
 *   jour au-delà d'un mois (décret n° 2020-1229 du 7 octobre 2020, art. 1).
 */

var PENALITE_JOUR = 15;

var DOCS = {
  conseil: [
    ["releves", "Les relevés du compte bancaire séparé du syndicat", "période"],
    ["balance", "La balance générale des comptes et le relevé des charges et produits de l’exercice", "exercice"],
    ["grand_livre", "Le grand livre des comptes", "exercice"],
    ["factures", "Les factures et pièces justificatives des dépenses", "période ou poste"],
    ["impayes", "L’état des impayés et des procédures de recouvrement en cours", ""],
    ["contrats", "Les contrats et marchés en cours, avec leurs avenants", ""],
    ["devis", "Les devis reçus pour", "objet"],
    ["assurances", "La carte professionnelle du syndic et ses attestations d’assurance de responsabilité civile et de garantie financière", ""],
    ["liste", "La liste à jour des copropriétaires", ""],
    ["procedures", "Les assignations en justice en cours et les décisions encore susceptibles de recours", ""],
    ["correspondance", "La correspondance échangée avec", "entreprise ou personne"]
  ],
  coproprietaire: [
    ["fiche", "La fiche synthétique de la copropriété", ""],
    ["acces", "Mes identifiants d’accès à l’espace en ligne sécurisé de la copropriété", ""],
    ["reglement", "Le règlement de copropriété, l’état descriptif de division et leurs modifications publiées", ""],
    ["pv", "Les procès-verbaux des trois dernières assemblées générales et les devis approuvés", ""],
    ["carnet", "Le carnet d’entretien de l’immeuble", ""],
    ["diagnostics", "Les diagnostics techniques des parties communes en cours de validité", ""],
    ["assurance_immeuble", "Le contrat d’assurance de l’immeuble en cours", ""],
    ["contrats_copro", "Les contrats et marchés en cours signés par le syndic, dont les contrats d’entretien", ""],
    ["contrat_syndic", "Le contrat de syndic en cours", ""],
    ["compte", "Mon compte individuel arrêté après la dernière approbation des comptes", ""],
    ["appels", "Mes appels de fonds des trois dernières années", ""],
    ["fonds_travaux", "La part du fonds de travaux rattachée à mon lot", ""]
  ]
};

var QUALITES = {
  president: "président du conseil syndical",
  membre: "membre du conseil syndical",
  coproprietaire: "copropriétaire"
};

function Saisie(message) { this.message = message; }
function texte(v, libelle, obligatoire, maxi) {
  v = (v || "").trim();
  if (obligatoire && !v) throw new Saisie(libelle + " : à remplir.");
  if (v.length > maxi) throw new Saisie(libelle + " : " + maxi + " caractères au plus.");
  return v;
}
function dateIso(v, libelle, obligatoire) {
  v = (v || "").trim();
  if (!v) { if (obligatoire) throw new Saisie(libelle + " : à remplir."); return ""; }
  if (!/^\d{4}-\d{2}-\d{2}$/.test(v) || isNaN(Date.parse(v + "T12:00:00"))) throw new Saisie(libelle + " : date invalide.");
  return v;
}
function milliers(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, "\u202f"); }
var MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];
function dateFr(iso) {
  var p = iso.split("-"), j = parseInt(p[2], 10);
  return (j === 1 ? "1er" : j) + " " + MOIS[parseInt(p[1], 10) - 1] + " " + p[0];
}
function iso(d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
function aujourdhui() { return iso(new Date()); }
function jour(isoDate) { var p = isoDate.split("-"); return new Date(+p[0], +p[1] - 1, +p[2], 12); }

/* « dans le délai d'un mois » : même quantième le mois suivant ; s'il n'existe pas (31 janvier),
   dernier jour du mois suivant. Les pénalités courent à partir du lendemain de cette échéance. */
function unMoisApres(isoDate) {
  var d = jour(isoDate), j = d.getDate();
  var cible = new Date(d.getFullYear(), d.getMonth() + 1, 1, 12);
  var dernier = new Date(cible.getFullYear(), cible.getMonth() + 1, 0, 12).getDate();
  cible.setDate(Math.min(j, dernier));
  return iso(cible);
}
function joursEntre(a, b) { return Math.round((jour(b) - jour(a)) / 86400000); }

/* Le calcul que la page affiche et que la relance reprend. */
function retard(reception, auJour) {
  var echeance = unMoisApres(reception);
  var jours = Math.max(0, joursEntre(echeance, auJour));
  return { echeance: echeance, jours: jours, montant: jours * PENALITE_JOUR };
}

function h(tag, attrs) {
  var el = document.createElement(tag);
  if (attrs) for (var k in attrs) el.setAttribute(k, attrs[k]);
  for (var i = 2; i < arguments.length; i++) {
    var c = arguments[i];
    if (c === null || c === undefined || c === false) continue;
    if (Array.isArray(c)) c.forEach(function (x) { if (x !== null && x !== undefined && x !== false) el.appendChild(typeof x === "string" ? document.createTextNode(x) : x); });
    else el.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
  }
  return el;
}
function lignes(t) {
  var out = [];
  t.split("\n").forEach(function (l, i) { if (i) out.push(h("br")); out.push(l); });
  return out;
}

function lireFormulaire(form) {
  var f = { docs: [] };
  Array.prototype.forEach.call(form.elements, function (el) {
    if (!el.name) return;
    if (el.name === "doc") { if (el.checked) f.docs.push(el.value); return; }
    if (el.type === "radio") { if (el.checked) f[el.name] = el.value; return; }
    f[el.name] = el.type === "checkbox" ? el.checked : el.value;
  });
  return f;
}

function cote(qualite) { return qualite === "coproprietaire" ? "coproprietaire" : "conseil"; }

function valider(f) {
  var d = {
    nature: f.nature === "relance" ? "relance" : "demande",
    qualite: QUALITES[f.qualite] ? f.qualite : "president",
    reunion: dateIso(f.reunion, "Date de la réunion du conseil syndical", false),
    nom: texte(f.nom, "Votre nom", true, 120),
    adresse: texte(f.adresse, "Votre adresse", true, 300),
    lots: texte(f.lots, "Vos numéros de lots", false, 60),
    lieu: texte(f.lieu, "Ville", false, 80),
    syndic_nom: texte(f.syndic_nom, "Nom du syndic", true, 120),
    syndic_adresse: texte(f.syndic_adresse, "Adresse du syndic", true, 300),
    residence_nom: texte(f.residence_nom, "Nom de la résidence", true, 120),
    residence_adresse: texte(f.residence_adresse, "Adresse de la résidence", true, 300),
    autre: texte(f.autre, "Autre document", false, 400),
    envoi: dateIso(f.envoi, "Date d’envoi de la première demande", false),
    reception: dateIso(f.reception, "Date de réception de la première demande", false),
    grand: !!f.grand,
    date: aujourdhui(),
    docs: []
  };
  var liste = DOCS[cote(d.qualite)];
  liste.forEach(function (x) {
    if (f.docs.indexOf(x[0]) < 0) return;
    var precision = texte(f["precision_" + x[0]], x[1], false, 160);
    if (x[2] && !precision && /pour$|avec$/.test(x[1])) throw new Saisie("« " + x[1] + " » : précisez " + x[2] + ".");
    d.docs.push(x[1] + (precision ? (/pour$|avec$/.test(x[1]) ? " " : " (") + precision + (/pour$|avec$/.test(x[1]) ? "" : ")") : ""));
  });
  if (d.autre) d.autre.split("\n").forEach(function (l) { l = l.trim(); if (l) d.docs.push(l.replace(/[.\s]+$/, "")); });
  if (!d.docs.length) throw new Saisie("Cochez au moins un document, ou décrivez-le dans « Autre document ».");
  if (d.nature === "relance") {
    if (!d.reception && !d.envoi) throw new Saisie("Relance : indiquez la date de réception de la première demande (avis de réception), ou à défaut sa date d’envoi.");
    var base = d.reception || d.envoi;
    if (base > d.date) throw new Saisie("La première demande ne peut pas être datée dans le futur.");
    d.retard = retard(base, d.date);
  }
  return d;
}

function introduction(d) {
  var lots = d.lots ? " (lot" + (/[,\s]/.test(d.lots) ? "s" : "") + " n° " + d.lots + ")" : "";
  var residence = "de la résidence " + d.residence_nom + ", " + d.residence_adresse.replace(/\n/g, ", ");
  if (cote(d.qualite) === "conseil") {
    return "En ma qualité de " + QUALITES[d.qualite] + " " + residence + ", et au nom du conseil syndical" +
      (d.reunion ? ", qui en a décidé lors de sa réunion du " + dateFr(d.reunion) : "") +
      ", je vous demande, en application de l’article 21 de la loi n° 65-557 du 10 juillet 1965, de nous transmettre une copie des documents suivants :";
  }
  return "Copropriétaire" + lots + " " + residence + ", je vous demande de me transmettre les documents suivants :";
}

function corpsDemande(d) {
  var out = [h("p", null, introduction(d)), h("ul", { "class": "liste-docs" }, d.docs.map(function (x) { return h("li", null, x + "."); }))];
  if (cote(d.qualite) === "conseil") {
    out.push(h("p", null, "Une transmission par voie électronique nous convient. L’article 21 prévoit qu’à défaut de transmission dans le délai d’un mois à compter de cette demande, des pénalités par jour de retard, d’un montant minimal de 15 euros, sont imputées sur votre rémunération forfaitaire annuelle et déduites lors de l’arrêté des comptes soumis à l’assemblée générale."));
  } else {
    out.push(h("p", null, "Ces documents font partie de ceux que le syndic professionnel met à la disposition des copropriétaires dans l’espace en ligne sécurisé de la copropriété (article 18 de la loi du 10 juillet 1965 et décret n° 2019-502 du 23 mai 2019). S’ils y figurent déjà, il vous suffit de m’indiquer où les trouver et de me communiquer mes identifiants si je ne les ai pas."));
    if (d.docs.some(function (x) { return x.indexOf("fiche synthétique") >= 0; })) {
      out.push(h("p", null, "Pour la fiche synthétique, l’article 8-2 de la même loi prévoit qu’à défaut de mise à disposition dans le délai d’un mois, des pénalités par jour de retard, de 15 euros, sont imputées sur la rémunération forfaitaire annuelle du syndic."));
    }
  }
  out.push(h("p", null, "Je vous remercie de bien vouloir m’accuser réception de cette demande."));
  return out;
}

function corpsRelance(d) {
  var r = d.retard, conseil = cote(d.qualite) === "conseil";
  var premiere = d.reception ? "que vous avez reçue le " + dateFr(d.reception) : "envoyée le " + dateFr(d.envoi);
  var out = [h("p", null, "Par lettre " + premiere + (conseil ? ", le conseil syndical vous a demandé" : ", je vous ai demandé") + ", en application " +
    (conseil ? "de l’article 21 de la loi n° 65-557 du 10 juillet 1965" : "de la loi n° 65-557 du 10 juillet 1965") + ", les documents suivants :"),
    h("ul", { "class": "liste-docs" }, d.docs.map(function (x) { return h("li", null, x + "."); }))];
  if (r.jours > 0) {
    out.push(h("p", null, "Le délai d’un mois a expiré le " + dateFr(r.echeance) + " et ces documents ne nous sont pas parvenus à ce jour."));
  } else {
    out.push(h("p", null, "À ce jour, ces documents ne nous sont pas parvenus. Le délai d’un mois expire le " + dateFr(r.echeance) + "."));
  }
  if (conseil) {
    out.push(h("p", null, r.jours > 0
      ? "Conformément à l’article 21, des pénalités par jour de retard, d’un montant minimal de 15 euros, sont imputées sur votre rémunération forfaitaire annuelle depuis le lendemain de cette date, soit au moins " + milliers(r.montant) + " euros au " + dateFr(d.date) + " (" + r.jours + " jour" + (r.jours > 1 ? "s" : "") + "). Le conseil syndical demandera qu’elles soient déduites de votre rémunération lors de l’arrêté des comptes soumis à la prochaine assemblée générale."
      : "Passé ce délai, l’article 21 prévoit des pénalités par jour de retard, d’un montant minimal de 15 euros, imputées sur votre rémunération forfaitaire annuelle."));
  } else if (d.docs.some(function (x) { return x.indexOf("fiche synthétique") >= 0; }) && r.jours > 0) {
    out.push(h("p", null, "Pour la fiche synthétique, l’article 8-2 prévoit une pénalité de 15 euros par jour de retard, imputée sur votre rémunération forfaitaire annuelle, soit " + milliers(r.montant) + " euros au " + dateFr(d.date) + "."));
  }
  out.push(h("p", null, "Je vous remercie de me transmettre ces documents dans les meilleurs délais" + (conseil ? ", ou de m’indiquer par écrit la date à laquelle vous le ferez." : ".")));
  return out;
}

function courrier(d) {
  var relance = d.nature === "relance";
  var objet = relance ? "Objet : relance — documents demandés le " + dateFr(d.reception || d.envoi) + " et toujours pas transmis"
    : (cote(d.qualite) === "conseil" ? "Objet : demande de documents du conseil syndical (article 21 de la loi du 10 juillet 1965)" : "Objet : demande de documents de la copropriété");
  var pied = d.residence_nom + " – " + (relance ? "relance de la demande de documents" : "demande de documents au syndic");
  var page = h("article", { "class": "page lettre", "aria-label": "La lettre" },
    h("div", { "class": "entete" },
      h("p", null, h("strong", null, d.nom), h("br"), lignes(d.adresse)),
      h("p", { "class": "destinataire" }, h("strong", null, d.syndic_nom), h("br"), lignes(d.syndic_adresse))),
    h("p", { "class": "droite" }, (d.lieu ? d.lieu + ", le " : "Le ") + dateFr(d.date)),
    h("p", { "class": "petit" }, h("strong", null, "Lettre recommandée avec demande d’avis de réception")),
    h("p", null, h("strong", null, objet)),
    h("p", null, "Madame, Monsieur,"),
    relance ? corpsRelance(d) : corpsDemande(d),
    h("p", null, "Je vous prie d’agréer, Madame, Monsieur, l’expression de mes salutations distinguées."),
    h("p", { "class": "signature" }, d.nom + (cote(d.qualite) === "conseil" ? ", " + QUALITES[d.qualite] : "")),
    h("p", { "class": "pied" }, pied));
  return [page];
}

function suivi(d) {
  /* encadré affiché sous l'aperçu, pas imprimé */
  var box = document.getElementById("suivi");
  box.textContent = "";
  if (d.nature === "demande") {
    box.appendChild(h("p", null, h("strong", null, "Après l’envoi : "),
      "notez la date de réception portée sur l’avis de réception. Le délai d’un mois part de là. Si rien n’arrive, revenez sur cette page, choisissez « Relance » et indiquez cette date : le courrier calculera le retard" +
      (cote(d.qualite) === "conseil" ? " et les pénalités." : ".")));
  } else {
    var r = d.retard;
    box.appendChild(h("p", null, h("strong", null, r.jours > 0 ? "Retard : " + r.jours + " jour" + (r.jours > 1 ? "s" : "") : "Pas encore de retard"),
      r.jours > 0 ? " depuis le " + dateFr(r.echeance) + (cote(d.qualite) === "conseil" ? ", soit au moins " + milliers(r.montant) + " € de pénalités à ce jour. Notez ce montant : il se demande à l’arrêté des comptes, en AG." : ".")
        : " : le délai d’un mois court jusqu’au " + dateFr(r.echeance) + ". Vous pouvez relancer dès maintenant, sans pénalité à réclamer."));
  }
  box.hidden = false;
}

function afficherDocs(form) {
  var c = cote(form.elements.qualite.value);
  document.getElementById("docs-conseil").hidden = c !== "conseil";
  document.getElementById("docs-coproprietaire").hidden = c !== "coproprietaire";
  document.getElementById("champ-reunion").hidden = c !== "conseil";
  document.getElementById("champ-lots").hidden = c === "conseil";
  var relance = form.elements.nature.value === "relance";
  document.getElementById("dates-relance").hidden = !relance;
  Array.prototype.forEach.call(form.querySelectorAll("input[name=doc]"), function (el) {
    var p = form.elements["precision_" + el.value];
    if (p) p.closest("label").hidden = !el.checked;
  });
}

if (typeof document !== "undefined") document.addEventListener("DOMContentLoaded", function () {
  var form = document.getElementById("form-documents");
  if (!form) return;
  var erreur = form.querySelector(".erreur");
  document.getElementById("apercu-titre").setAttribute("tabindex", "-1");
  form.addEventListener("change", function () { afficherDocs(form); });
  afficherDocs(form);

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    erreur.hidden = true;
    var d;
    try { d = valider(lireFormulaire(form)); }
    catch (e) {
      if (!(e instanceof Saisie)) throw e;
      erreur.textContent = e.message; erreur.hidden = false; erreur.scrollIntoView({ block: "center" });
      return;
    }
    var doc = document.getElementById("document");
    doc.textContent = "";
    doc.className = "document" + (d.grand ? " grand" : "");
    courrier(d).forEach(function (p) { doc.appendChild(p); });
    suivi(d);
    var apercu = document.getElementById("apercu");
    apercu.hidden = false;
    document.getElementById("apercu-titre").focus({ preventScroll: true });
    apercu.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  });
  document.getElementById("imprimer").addEventListener("click", function () { window.print(); });
  document.getElementById("modifier").addEventListener("click", function () { form.scrollIntoView(); });
});

if (typeof module !== "undefined") module.exports = { unMoisApres: unMoisApres, retard: retard, joursEntre: joursEntre };
