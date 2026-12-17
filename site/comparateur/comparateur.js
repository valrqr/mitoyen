/* Comparateur de contrats de syndic — mitoyen.app/comparateur
   Tout se passe dans le navigateur : aucune donnée n'est envoyée.
   Les rubriques suivent la fiche d'information de l'arrêté du 30 juillet 2021. */
"use strict";
(function () {
  var CLE = "mitoyen-comparateur-v1";
  var DEFAUT = {
    version: "2026-12-17", plafond_etat_date_ttc: 380,
    source_plafond: "Plafond indiqué sur la fiche d'information du syndic (arrêté du 30 juillet 2021)",
    duree_reunion_cs_h: 2, duree_visite_h: 1, duree_sinistre_h: 3, nb_offres: 3,
    profil_defaut: { ag_supp_an: 0, cs_reunions_an: 2, ag_duree_h: 2, visites_an: 1, sinistres_an: 0, ventes_an: 1 }
  };
  var TEMPS = "au temps passé", FORFAIT = "tarif forfaitaire";

  var RUBRIQUES = [
    { legende: "1. Informations générales", champs: [
      { n: "nom", l: "Nom du syndic", t: "text", req: true },
      { n: "duree_mois", l: "Durée du contrat", t: "num", u: "mois", req: true } ] },
    { legende: "2. Forfait", champs: [
      { n: "forfait_ttc", l: "Rémunération forfaitaire annuelle", t: "num", u: "€ TTC", req: true },
      { n: "revision", l: "Révision du forfait après 12 mois", t: "sel", o: ["", "non", "oui"] } ] },
    { legende: "2.1 Prestations obligatoirement incluses", champs: [
      { n: "visites_nb", l: "Visites et vérifications par an", t: "num", u: "par an", req: true },
      { n: "visite_president", l: "En présence du président du conseil syndical", t: "sel", o: ["", "oui", "non"] },
      { n: "ag_duree_h", l: "Durée de l’AG annuelle incluse", t: "num", u: "heures", req: true },
      { n: "ag_plage", l: "Plage horaire de l’AG annuelle", t: "text", aide: "Exemple : du lundi au vendredi, de 9 h à 20 h." } ] },
    { legende: "2.2 Prestations optionnelles incluses", champs: [
      { n: "ag_supp_incluses", l: "AG supplémentaires incluses", t: "sel", o: ["", "non", "oui"] },
      { n: "cs_incluses_nb", l: "Réunions avec le conseil syndical incluses", t: "num", u: "par an", aide: "0 si la fiche indique « non »." },
      { n: "depassement_h_ttc", l: "Coût horaire des dépassements d’horaires ou de durée", t: "num", u: "€ TTC / h" } ] },
    { legende: "3. Prestations particulières, hors forfait", champs: [
      { n: "mode", l: "Mode de rémunération", t: "sel", o: ["", TEMPS, FORFAIT], req: true },
      { n: "cout_horaire_ttc", l: "Coût horaire unique", t: "num", u: "€ TTC / h", si: TEMPS },
      { n: "prix_ag_ttc", l: "AG supplémentaire", t: "num", u: "€ TTC", si: FORFAIT },
      { n: "prix_cs_ttc", l: "Réunion supplémentaire avec le conseil syndical", t: "num", u: "€ TTC", si: FORFAIT },
      { n: "prix_visite_ttc", l: "Visite supplémentaire", t: "num", u: "€ TTC", si: FORFAIT },
      { n: "prix_sinistre_ttc", l: "Sinistre : déplacement et suivi auprès de l’assureur", t: "num", u: "€ TTC", si: FORFAIT } ] },
    { legende: "4. Frais à la charge d’un seul copropriétaire", champs: [
      { n: "etat_date_ttc", l: "État daté (payé par le vendeur)", t: "num", u: "€ TTC" },
      { n: "mise_en_demeure_ttc", l: "Mise en demeure d’un copropriétaire débiteur", t: "num", u: "€ TTC" } ] },
    { legende: "Notes", champs: [
      { n: "notes", l: "Qualité de service, réactivité, gestionnaire attitré… (non chiffré)", t: "area", pleine: true } ] }
  ];
  var LIBELLE = {};
  RUBRIQUES.forEach(function (r) { r.champs.forEach(function (c) { LIBELLE[c.n] = c.l; }); });

  var R = DEFAUT, etat = null;
  var euros = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
  var $ = function (id) { return document.getElementById(id); };

  function num(v) {
    if (v === undefined || v === null) return null;
    var s = String(v).trim().replace(/\s/g, "").replace(",", ".");
    if (s === "") return null;
    var x = parseFloat(s);
    return isFinite(x) ? x : null;
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function fmt(x) { return x === null || x === undefined ? "—" : euros.format(Math.round(x)); }
  function pluriel(n, mot) { return n + " " + mot + (n > 1 ? "s" : ""); }

  /* ---------- formulaires des offres ---------- */
  function champHTML(c, i) {
    var id = "o" + i + "_" + c.n, attr = ' name="' + c.n + '" id="' + id + '"';
    var titre = '<span class="titre-champ">' + esc(c.l) + (c.req ? "" : ' <span class="discret">Si indiqué</span>') + "</span>";
    var champ;
    if (c.t === "sel") {
      champ = "<select" + attr + ">" + c.o.map(function (o) {
        return '<option value="' + esc(o) + '">' + (o === "" ? "—" : esc(o)) + "</option>";
      }).join("") + "</select>";
    } else if (c.t === "area") {
      champ = "<textarea" + attr + ' rows="2" maxlength="600"></textarea>';
    } else if (c.t === "num") {
      champ = '<input type="text" inputmode="decimal" autocomplete="off"' + attr + ">";
    } else {
      champ = '<input type="text" maxlength="120" autocomplete="off"' + attr + ">";
    }
    // Chaque champ a la même structure (titre, champ + unité, aide) pour rester aligné sur sa rangée.
    if (c.t !== "area") champ = '<span class="unite">' + champ + "<span>" + esc(c.u || "") + "</span></span>";
    var aide = ' <span class="aide">' + esc(c.aide || "") + "</span>";
    return '<label' + (c.pleine ? ' class="pleine"' : "") + (c.si ? ' data-si="' + esc(c.si) + '"' : "") + ">" + titre + " " + champ + aide + "</label>";
  }
  function construireOffres() {
    var html = "";
    for (var i = 0; i < R.nb_offres; i++) {
      html += '<details class="offre"' + (i === 0 ? " open" : "") + ' data-i="' + i + '"><summary><span class="titre-offre">Offre ' + (i + 1) +
        '</span><span class="petit resume-offre"></span></summary><form class="carte" novalidate data-i="' + i + '">';
      RUBRIQUES.forEach(function (r) {
        html += "<fieldset><legend>" + esc(r.legende) + '</legend><div class="deux">' +
          r.champs.map(function (c) { return champHTML(c, i); }).join("") + "</div></fieldset>";
      });
      html += "</form></details>";
    }
    $("offres").innerHTML = html;
  }

  /* ---------- état ---------- */
  function etatVide() {
    var o = [];
    for (var i = 0; i < R.nb_offres; i++) o.push({});
    var p = {};
    Object.keys(R.profil_defaut).forEach(function (k) { p[k] = String(R.profil_defaut[k]); });
    return { profil: p, offres: o };
  }
  function lireFormulaires() {
    var p = {};
    Array.prototype.forEach.call($("form-profil").elements, function (el) { if (el.name) p[el.name] = el.value; });
    var offres = [];
    Array.prototype.forEach.call(document.querySelectorAll("#offres form"), function (f) {
      var o = {};
      Array.prototype.forEach.call(f.elements, function (el) { if (el.name) o[el.name] = el.value; });
      offres.push(o);
    });
    return { profil: p, offres: offres };
  }
  function remplirFormulaires(e) {
    Array.prototype.forEach.call($("form-profil").elements, function (el) {
      if (el.name) el.value = e.profil[el.name] != null ? e.profil[el.name] : "";
    });
    Array.prototype.forEach.call(document.querySelectorAll("#offres form"), function (f, i) {
      var o = e.offres[i] || {};
      Array.prototype.forEach.call(f.elements, function (el) { if (el.name) el.value = o[el.name] != null ? o[el.name] : ""; });
    });
  }
  function sauver() {
    try { localStorage.setItem(CLE, JSON.stringify(etat)); $("etat-sauvegarde").textContent = "Saisie conservée dans ce navigateur."; }
    catch (e) { $("etat-sauvegarde").textContent = "Ce navigateur ne permet pas de conserver la saisie : pensez à l’enregistrer dans un fichier."; }
  }
  function charger() {
    try { var s = localStorage.getItem(CLE); if (s) return normaliser(JSON.parse(s)); } catch (e) { /* stockage indisponible */ }
    return etatVide();
  }
  function normaliser(e) {
    var base = etatVide();
    if (!e || typeof e !== "object") return base;
    if (e.profil && typeof e.profil === "object") Object.keys(e.profil).forEach(function (k) { base.profil[k] = String(e.profil[k]); });
    if (Array.isArray(e.offres)) e.offres.slice(0, R.nb_offres).forEach(function (o, i) {
      if (o && typeof o === "object") Object.keys(o).forEach(function (k) { if (k in LIBELLE) base.offres[i][k] = String(o[k]); });
    });
    return base;
  }

  /* ---------- calcul ---------- */
  function profilChiffres(p) {
    var g = function (k) { var v = num(p[k]); return v === null ? 0 : Math.max(0, v); };
    return { nom: (p.nom || "").trim(), lots: num(p.lots), ag_duree_h: g("ag_duree_h"), ag_supp_an: g("ag_supp_an"),
      cs_reunions_an: g("cs_reunions_an"), visites_an: g("visites_an"), sinistres_an: g("sinistres_an"), ventes_an: g("ventes_an") };
  }
  function offreActive(o) { return (o.nom || "").trim() !== "" || num(o.forfait_ttc) !== null; }

  function calculer(p, o) {
    var manque = [];
    function besoin(champ) {
      var v = num(o[champ]);
      if (v === null) { if (manque.indexOf(LIBELLE[champ]) < 0) manque.push(LIBELLE[champ]); return 0; }
      return v;
    }
    function prix(champForfait, heures) {
      if (o.mode === FORFAIT) return besoin(champForfait);
      if (o.mode === TEMPS) return heures * besoin("cout_horaire_ttc");
      if (manque.indexOf(LIBELLE.mode) < 0) manque.push(LIBELLE.mode);
      return 0;
    }
    var l = { a_preciser: {} };
    function ligne(cle, calcul) {
      var avant = manque.length, v = calcul();
      if (manque.length > avant) l.a_preciser[cle] = true;
      return v;
    }
    l.forfait = ligne("forfait", function () { return besoin("forfait_ttc"); });
    l.ag_supp = ligne("ag_supp", function () { return p.ag_supp_an > 0 && o.ag_supp_incluses !== "oui" ? p.ag_supp_an * prix("prix_ag_ttc", Math.max(p.ag_duree_h, 1)) : 0; });
    l.cs = ligne("cs", function () {
      var csIncl = p.cs_reunions_an > 0 ? besoin("cs_incluses_nb") : (num(o.cs_incluses_nb) || 0);
      l.cs_extra_nb = Math.max(0, p.cs_reunions_an - csIncl);
      return l.cs_extra_nb > 0 ? l.cs_extra_nb * prix("prix_cs_ttc", R.duree_reunion_cs_h) : 0;
    });
    l.depassement = ligne("depassement", function () {
      var agIncl = num(o.ag_duree_h);
      if (agIncl === null && p.ag_duree_h > 0) besoin("ag_duree_h");
      l.depassement_h = agIncl === null ? 0 : Math.max(0, p.ag_duree_h - agIncl);
      return l.depassement_h > 0 ? l.depassement_h * besoin("depassement_h_ttc") : 0;
    });
    l.visites = ligne("visites", function () {
      var visIncl = p.visites_an > 0 ? besoin("visites_nb") : (num(o.visites_nb) || 0);
      l.visites_extra_nb = Math.max(0, p.visites_an - visIncl);
      return l.visites_extra_nb > 0 ? l.visites_extra_nb * prix("prix_visite_ttc", R.duree_visite_h) : 0;
    });
    l.sinistres = ligne("sinistres", function () { return p.sinistres_an > 0 ? p.sinistres_an * prix("prix_sinistre_ttc", R.duree_sinistre_h) : 0; });
    l.total = l.forfait + l.ag_supp + l.cs + l.depassement + l.visites + l.sinistres;
    l.par_lot = p.lots && p.lots > 0 ? l.total / p.lots : null;
    var duree = num(o.duree_mois);
    l.duree_mois = duree;
    l.sur_duree = duree && duree > 0 ? l.total * duree / 12 : null;
    var ed = num(o.etat_date_ttc);
    l.etat_date_an = p.ventes_an > 0 ? (ed === null ? null : ed * p.ventes_an) : 0;
    l.manque = manque;
    return l;
  }

  function vigilance(p, o, l) {
    var a = [];
    var requis = [];
    RUBRIQUES.forEach(function (r) { r.champs.forEach(function (c) { if (c.req && (o[c.n] || "").trim() === "") requis.push(c.l); }); });
    if (requis.length) a.push({ fort: true, t: "À demander au syndic, la fiche doit être complète : " + requis.join(", ") + "." });
    var autres = l.manque.filter(function (m) { return requis.indexOf(m) < 0; });
    if (autres.length) a.push({ fort: true, t: "Estimation partielle, montant manquant pour : " + autres.join(", ") + "." });
    if (l.cs_extra_nb > 0) {
      var incl = num(o.cs_incluses_nb) || 0;
      a.push({ fort: true, t: pluriel(incl, "réunion") + " avec le conseil syndical incluse" + (incl > 1 ? "s" : "") + " pour " + p.cs_reunions_an +
        " souhaitée" + (p.cs_reunions_an > 1 ? "s" : "") + " : " + l.cs_extra_nb + " facturée" + (l.cs_extra_nb > 1 ? "s" : "") + " en plus." });
    }
    if (l.depassement_h > 0) a.push({ fort: true, t: "AG annuelle incluse : " + num(o.ag_duree_h) + " h, vos AG durent " + p.ag_duree_h + " h. Le dépassement est facturé chaque année." });
    if (p.ag_supp_an > 0 && o.ag_supp_incluses !== "oui") a.push({ fort: false, t: "AG supplémentaires non incluses : " + p.ag_supp_an + " par an facturée" + (p.ag_supp_an > 1 ? "s" : "") + " en plus." });
    var ed = num(o.etat_date_ttc);
    if (ed !== null && ed > R.plafond_etat_date_ttc) a.push({ fort: true, t: "État daté à " + fmt(ed) + " TTC, au-dessus du plafond de " + fmt(R.plafond_etat_date_ttc) + " TTC indiqué sur la fiche." });
    if (o.revision === "oui") a.push({ fort: false, t: "Révision du forfait prévue : demander l’indice ou le taux appliqué." });
    if (o.visite_president === "non") a.push({ fort: false, t: "Les visites se font sans le président du conseil syndical." });
    return a;
  }

  /* ---------- affichage ---------- */
  function afficher() {
    var p = profilChiffres(etat.profil);
    var lignes = [], noms = [];
    etat.offres.forEach(function (o, i) {
      var resume = document.querySelector('.offre[data-i="' + i + '"] .resume-offre');
      var titre = document.querySelector('.offre[data-i="' + i + '"] .titre-offre');
      titre.textContent = (o.nom || "").trim() ? (o.nom || "").trim() : "Offre " + (i + 1);
      if (!offreActive(o)) { resume.textContent = "À remplir"; return; }
      var l = calculer(p, o);
      resume.textContent = fmt(l.total) + " par an" + (l.manque.length ? " (partiel)" : "");
      lignes.push({ o: o, l: l, v: vigilance(p, o, l), nom: (o.nom || "").trim() || "Offre " + (i + 1) });
    });
    // formulaires : afficher les tarifs du bon mode
    Array.prototype.forEach.call(document.querySelectorAll("#offres form"), function (f) {
      var m = f.elements.mode.value;
      Array.prototype.forEach.call(f.querySelectorAll("label[data-si]"), function (lab) { lab.hidden = lab.getAttribute("data-si") !== m; });
    });
    if (!lignes.length) {
      $("zone-resultats").innerHTML = "<p>Saisissez au moins une offre (nom et forfait) pour voir la comparaison.</p>";
      $("zone-vigilance").innerHTML = "";
      $("voir-synthese").disabled = true;
      return { p: p, lignes: lignes };
    }
    $("voir-synthese").disabled = false;
    var completes = lignes.filter(function (x) { return !x.l.manque.length; });
    var min = completes.length ? Math.min.apply(null, completes.map(function (x) { return x.l.total; })) : null;
    var plusieurs = lignes.length > 1;
    function estMeilleur(x) { return plusieurs && min !== null && !x.l.manque.length && x.l.total === min; }
    function ligne(titre, f, classe) {
      return '<tr' + (classe ? ' class="' + classe + '"' : "") + "><th scope=\"row\">" + titre + "</th>" + lignes.map(function (x) {
        var v = f(x.l);
        var meilleur = classe === "total" && estMeilleur(x);
        return '<td class="nb' + (meilleur ? " meilleur" : "") + '">' + (typeof v === "string" ? v : fmt(v)) + "</td>";
      }).join("") + "</tr>";
    }
    var html = '<div class="defile"><table class="donnees"><thead><tr><th scope="col">Poste</th>' + lignes.map(function (x) {
      return '<th scope="col" class="nb">' + esc(x.nom) + (x.l.manque.length ? '<span class="incomplet">estimation partielle</span>' : "") + "</th>";
    }).join("") + "</tr></thead><tbody>";
    POSTES.forEach(function (ps) { html += ligne(ps[0], function (l) { return montant(l, ps[1]); }); });
    html += ligne("Coût annuel estimé", function (l) { return l.total; }, "total");
    html += ligne("Par lot et par an", function (l) { return l.par_lot === null ? "—" : fmt(l.par_lot); });
    html += ligne("Sur la durée du contrat", function (l) { return l.sur_duree === null ? "—" : fmt(l.sur_duree) + '<span class="petit"> (' + l.duree_mois + " mois)</span>"; });
    html += ligne("Hors total : états datés par an, payés par les vendeurs", function (l) { return l.etat_date_an === null ? "non renseigné" : fmt(l.etat_date_an); }, "hors");
    html += "</tbody></table></div>";
    var partielles = lignes.filter(function (x) { return x.l.manque.length; }).map(function (x) { return esc(x.nom); });
    if (plusieurs && min !== null) {
      var moinsCher = lignes.filter(estMeilleur).map(function (x) { return esc(x.nom); }).join(" et ");
      html += '<p class="atout"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M4 12l5 5L20 6"/></svg><span>Selon vos hypothèses, l’offre complète la moins chère est <strong>' + moinsCher +
        "</strong>. Le prix n’est qu’un critère : comparez aussi la qualité de service et les points de vigilance.</span></p>";
    }
    if (plusieurs && partielles.length) {
      html += '<p class="erreur">Estimation partielle pour ' + partielles.join(" et ") + " : des montants manquent dans la fiche. Son coût réel est sans doute plus élevé ; complétez-la avant de conclure.</p>";
    } else if (!plusieurs) {
      html += '<p class="note">Une seule offre saisie : la mise en concurrence suppose d’en comparer plusieurs.</p>';
    }
    if (!(p.lots > 0)) html += '<p class="erreur">Indiquez le nombre de lots principaux pour obtenir le coût par lot.</p>';
    html += '<p class="hypotheses">Hypothèses : ' + hypotheses(p).join(" · ") + ".</p>";
    $("zone-resultats").innerHTML = html;
    $("zone-vigilance").innerHTML = lignes.map(function (x) {
      return "<article><h3>" + esc(x.nom) + "</h3>" + (x.v.length ? "<ul>" + x.v.map(function (a) {
        return '<li class="' + (a.fort ? "attention" : "") + '">' + esc(a.t) + "</li>";
      }).join("") + "</ul>" : '<p class="aucun">Aucun point particulier relevé.</p>') + "</article>";
    }).join("");
    return { p: p, lignes: lignes };
  }
  var POSTES = [["Forfait annuel", "forfait"], ["AG supplémentaires", "ag_supp"], ["Réunions du conseil syndical en plus", "cs"],
    ["Dépassement de durée de l’AG", "depassement"], ["Visites en plus", "visites"], ["Sinistres", "sinistres"]];
  function montant(l, cle) { return l.a_preciser[cle] ? "à préciser" : fmt(l[cle]); }
  function hypotheses(p) {
    return [
      "AG annuelle de " + p.ag_duree_h + " h",
      pluriel(p.ag_supp_an, "AG supplémentaire") + " par an",
      pluriel(p.cs_reunions_an, "réunion") + " avec le conseil syndical (" + R.duree_reunion_cs_h + " h chacune)",
      pluriel(p.visites_an, "visite") + " par an (" + R.duree_visite_h + " h)",
      p.sinistres_an + " sinistre" + (p.sinistres_an > 1 ? "s" : "") + " par an (" + R.duree_sinistre_h + " h de suivi au temps passé)",
      p.ventes_an + " vente" + (p.ventes_an > 1 ? "s" : "") + " par an"
    ];
  }

  /* ---------- synthèse imprimable ---------- */
  function synthese() {
    var r = afficher(), p = r.p, lignes = r.lignes;
    if (!lignes.length) return;
    var auj = new Date().toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
    var completes = lignes.filter(function (x) { return !x.l.manque.length; });
    var min = completes.length ? Math.min.apply(null, completes.map(function (x) { return x.l.total; })) : null;
    var h = '<div class="page"><div class="en-tete-kit"><img src="/icone.svg" alt=""><span><b>Mise en concurrence du contrat de syndic</b><small>Synthèse du conseil syndical' +
      (p.nom ? " · " + esc(p.nom) : "") + (p.lots ? " · " + pluriel(p.lots, "lot") + " principaux" : "") + " · " + auj + "</small></span></div>";
    h += '<p class="bandeau">COÛT ANNUEL ESTIMÉ POUR LE SYNDICAT DES COPROPRIÉTAIRES</p><div class="essentiel">' + lignes.map(function (x) {
      return '<div class="' + (lignes.length > 1 && !x.l.manque.length && x.l.total === min ? "eco" : "") + '"><span>' + esc(x.nom) + "</span><b>" + fmt(x.l.total) + "</b><small>" +
        (x.l.par_lot !== null ? fmt(x.l.par_lot) + " par lot · " : "") + (x.l.duree_mois ? x.l.duree_mois + " mois" : "durée non indiquée") +
        (x.l.manque.length ? " · partiel" : "") + "</small></div>";
    }).join("") + "</div>";
    var rows = POSTES.filter(function (ps) {
      return ps[1] === "forfait" || lignes.some(function (x) { return x.l[ps[1]] !== 0 || x.l.a_preciser[ps[1]]; });
    });
    h += '<h4>Détail</h4><table class="chiffres-doc"><thead><tr><th>Poste</th>' + lignes.map(function (x) { return '<th class="n">' + esc(x.nom) + "</th>"; }).join("") + "</tr></thead><tbody>";
    rows.forEach(function (rw) { h += "<tr><td>" + rw[0] + "</td>" + lignes.map(function (x) { return '<td class="n">' + montant(x.l, rw[1]) + "</td>"; }).join("") + "</tr>"; });
    h += '<tr class="total"><td>Coût annuel estimé</td>' + lignes.map(function (x) { return '<td class="n">' + fmt(x.l.total) + "</td>"; }).join("") + "</tr>";
    h += "<tr><td>États datés par an (payés par les vendeurs, hors total)</td>" + lignes.map(function (x) {
      return '<td class="n">' + (x.l.etat_date_an === null ? "non renseigné" : fmt(x.l.etat_date_an)) + "</td>"; }).join("") + "</tr></tbody></table>";
    h += "<h4>Points à faire préciser</h4>" + lignes.map(function (x) {
      return '<div class="question"><b>' + esc(x.nom) + "</b>" + (x.v.length ? "<ol>" + x.v.map(function (a) { return "<li>" + esc(a.t) + "</li>"; }).join("") + "</ol>" : "<p>Aucun point particulier relevé.</p>") +
        ((x.o.notes || "").trim() ? '<p class="petit">Notes du conseil syndical : ' + esc(x.o.notes.trim()) + "</p>" : "") + "</div>";
    }).join("");
    h += '<p class="petit avert"><b>Hypothèses :</b> ' + hypotheses(p).join(" · ") + '. Estimation établie à partir des fiches d’information des syndics. Outil d’aide à la comparaison : il ne remplace ni la lecture des contrats ni l’avis d’un professionnel. Le contrat signé prime sur la fiche.</p>';
    h += '<p class="pied">Préparé avec mitoyen.app/comparateur, outil gratuit, le ' + auj + ".</p></div>";
    $("document").innerHTML = h;
    $("apercu").hidden = false;
    $("apercu-titre").focus();
  }

  /* ---------- fichiers ---------- */
  function exporter() {
    var blob = new Blob([JSON.stringify({ outil: "mitoyen-comparateur", version: 1, donnees: etat }, null, 2)], { type: "application/json" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "comparaison-syndic.json";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
  }
  function importer(fichier) {
    var lecteur = new FileReader();
    lecteur.onload = function () {
      try {
        var j = JSON.parse(lecteur.result);
        etat = normaliser(j && j.donnees ? j.donnees : j);
        remplirFormulaires(etat); sauver(); afficher();
        $("etat-sauvegarde").textContent = "Fichier ouvert.";
      } catch (e) { $("etat-sauvegarde").textContent = "Ce fichier n’a pas pu être lu."; }
    };
    lecteur.readAsText(fichier);
  }

  /* ---------- démarrage ---------- */
  function demarrer() {
    construireOffres();
    etat = charger();
    remplirFormulaires(etat);
    afficher();
    document.querySelector("main").addEventListener("input", function (e) {
      if (!e.target.closest("#form-profil, #offres")) return;
      etat = lireFormulaires(); sauver(); afficher();
      if (!$("apercu").hidden) $("apercu").hidden = true;
    });
    document.querySelector("main").addEventListener("change", function (e) {
      if (e.target.tagName === "SELECT") { etat = lireFormulaires(); sauver(); afficher(); }
    });
    $("voir-synthese").addEventListener("click", synthese);
    $("imprimer").addEventListener("click", function () { window.print(); });
    $("exporter").addEventListener("click", exporter);
    $("importer").addEventListener("change", function (e) { if (e.target.files[0]) importer(e.target.files[0]); e.target.value = ""; });
    $("effacer").addEventListener("click", function () {
      if (!window.confirm("Effacer toute la saisie de ce navigateur ?")) return;
      etat = etatVide(); remplirFormulaires(etat); sauver(); afficher(); $("apercu").hidden = true;
    });
  }
  fetch("/comparateur/reglages.json", { cache: "no-cache" })
    .then(function (r) { return r.ok ? r.json() : DEFAUT; })
    .catch(function () { return DEFAUT; })
    .then(function (j) {
      R = Object.assign({}, DEFAUT, j || {});
      R.profil_defaut = Object.assign({}, DEFAUT.profil_defaut, (j && j.profil_defaut) || {});
      demarrer();
    });
})();
