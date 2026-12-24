"""
compta.py — Comptabilité en partie double du syndicat des copropriétaires.

Toute copropriété qui dépasse le régime simplifié (plus de 5 lots principaux et un
budget moyen d'au moins 15 000 € sur trois exercices, loi 1965 art. 14-3) tient une
comptabilité d'engagement en partie double, selon le plan comptable du décret
n° 2005-240 et de l'arrêté du 14 mars 2005.

Principe : Mitoyen ne fait rien saisir deux fois. Le journal est RECALCULÉ à partir
de ce qui existe déjà :
  - les appels de fonds validés          -> copropriétaires / provisions ;
  - les ajustements du recouvrement       -> copropriétaires / produits ou avoirs ;
  - les factures saisies                  -> charges / fournisseurs ;
  - chaque ligne du relevé bancaire       -> banque / copropriétaire, fournisseur
                                             ou compte d'attente s'il reste à affecter ;
  - les soldes d'ouverture (à-nouveaux).
Rien ne disparaît : une opération bancaire non expliquée va au compte 471 (attente),
jamais dans un compte d'ajustement. La balance doit donc toujours tomber juste, et
le solde du compte 512 doit égaler celui du relevé.

⚠️ Le plan comptable ci-dessous reprend la nomenclature de l'arrêté du 14 mars 2005.
Avant un usage réel, le comparer au texte en vigueur sur Légifrance, en particulier
les comptes du fonds de travaux (105, 4505), ajoutés après la loi ALUR. Aide à la
gestion, pas un conseil comptable ; l'ADIL du département renseigne gratuitement.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

CENT = Decimal("0.01")
ZERO = Decimal("0")

# --------------------------------------------------------------------------- #
# Plan comptable (extrait utile aux petites copropriétés)
# --------------------------------------------------------------------------- #
PLAN = {
    "102": "Provisions pour travaux décidés",
    "103": "Avances",
    "105": "Fonds de travaux",
    "12": "Solde en attente sur travaux et opérations exceptionnelles",
    "401": "Fournisseurs",
    "408": "Fournisseurs, factures non parvenues",
    "4501": "Copropriétaire, budget prévisionnel",
    "4502": "Copropriétaire, travaux et opérations exceptionnelles",
    "4503": "Copropriétaire, avances",
    "4505": "Copropriétaire, fonds de travaux",
    "459": "Copropriétaires, créances douteuses",
    "471": "Compte d'attente",
    "486": "Charges payées d'avance",
    "487": "Produits encaissés d'avance",
    "512": "Banque, compte séparé du syndicat",
    "601": "Eau",
    "602": "Électricité",
    "603": "Chauffage, énergie et combustibles",
    "604": "Achats de produits d'entretien et petits équipements",
    "606": "Fournitures",
    "611": "Nettoyage des locaux",
    "612": "Locations immobilières",
    "614": "Contrats de maintenance",
    "615": "Entretien et petites réparations",
    "616": "Primes d'assurances",
    "621": "Rémunérations du syndic sur gestion copropriété",
    "623": "Rémunérations de tiers intervenants",
    "624": "Frais du conseil syndical",
    "63": "Impôts, taxes et versements assimilés",
    "64": "Frais de personnel",
    "66": "Charges financières (frais bancaires, agios)",
    "671": "Travaux décidés par l'assemblée générale",
    "672": "Travaux urgents",
    "677": "Pertes sur créances irrécouvrables",
    "678": "Charges exceptionnelles",
    "701": "Provisions sur opérations courantes",
    "702": "Provisions sur travaux et opérations exceptionnelles",
    "703": "Avances",
    "711": "Subventions",
    "713": "Indemnités d'assurances",
    "714": "Produits divers",
    "716": "Produits financiers",
    "718": "Produits exceptionnels",
}
CLASSES = {"1": "Provisions, avances, fonds", "4": "Tiers", "5": "Comptes financiers",
           "6": "Charges", "7": "Produits"}

# Poste du budget -> compte de charge, quand la fiche ne le précise pas
MOTS_CHARGES = [
    (("assurance",), "616"), (("electricite",), "602"), (("eau",), "601"),
    (("chauffage", "gaz", "fioul", "energie"), "603"), (("menage", "nettoyage", "proprete"), "611"),
    (("maintenance", "contrat"), "614"), (("jardin", "entretien", "reparation"), "615"),
    (("banque", "bancaire", "agios"), "66"), (("syndic", "outil", "logiciel"), "621"),
    (("taxe", "impot"), "63"), (("conseil syndical",), "624"), (("honoraire", "expert", "avocat"), "623"),
    (("produit d'entretien", "fourniture"), "604"),
]
# Nature d'un ajustement du recouvrement -> compte de contrepartie (crédit si dû, débit si avoir)
AJUSTEMENTS = {"travaux": ("4502", "702"), "frais_recouvrement": ("4501", "714"),
               "autre": ("4501", "714"), "avoir": ("4501", "701")}


class ComptaInvalide(ValueError):
    pass


def _d(x) -> Decimal:
    return Decimal(str(x)).quantize(CENT)


def _norm(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t or "") if unicodedata.category(c) != "Mn").lower()


def libelle_compte(compte: str) -> str:
    racine, _, aux = compte.partition(".")
    for n in range(len(racine), 0, -1):
        if racine[:n] in PLAN:
            return PLAN[racine[:n]] + (f" — {aux}" if aux else "")
    return compte


def compte_charge(poste: dict) -> str:
    """Compte de charge d'un poste du budget : celui de la fiche, sinon deviné du libellé."""
    if poste.get("compte"):
        return str(poste["compte"])
    lib = _norm(poste.get("libelle", ""))
    for mots, compte in MOTS_CHARGES:
        if any(m in lib for m in mots):
            return compte
    return "615"


def tiers(compte: str, cle: str) -> str:
    """Compte auxiliaire : 4501.CP03, 401.ASCENSEURS-EXEMPLE…"""
    cle = re.sub(r"[^A-Z0-9]+", "-", _norm(cle).upper()).strip("-")[:30] or "DIVERS"
    return f"{compte}.{cle}"


# --------------------------------------------------------------------------- #
# Stockage : soldes d'ouverture, factures, affectation des dépenses
# --------------------------------------------------------------------------- #
def dossier(racine: Path, copro: str) -> Path:
    return Path(racine) / copro / "compta"


def _lire(f: Path, defaut):
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else defaut


def _ecrire(f: Path, contenu) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(contenu, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def charger(racine: Path, copro: str) -> dict:
    d = dossier(racine, copro)
    return {"ouverture": _lire(d / "ouverture.json", None), "factures": _lire(d / "factures.json", []),
            "depenses": _lire(d / "depenses.json", {}), "budgets": _lire(d / "budgets.json", {}),
            "operations_votees": _lire(d / "operations_votees.json", []),
            "clotures": _lire(d / "clotures.json", [])}


def definir_ouverture(racine: Path, copro: str, jour: date, banque: str, soldes_coproprietaires: dict,
                      fonds_travaux: str = "0", fournisseurs: dict | None = None) -> dict:
    """Soldes au premier jour de la tenue des comptes dans Mitoyen (repris du dernier
    exercice approuvé ou de l'état transmis par l'ancien syndic). Un solde copropriétaire
    positif = il doit ; négatif = il a payé d'avance."""
    if charger(racine, copro)["clotures"]:
        raise ComptaInvalide("Un exercice est déjà clos : les soldes d'ouverture ne se modifient plus. "
                             "Rouvrez d'abord les exercices clos, du plus récent au plus ancien.")
    o = {"date": jour.isoformat(), "banque": str(_d(banque)), "fonds_travaux": str(_d(fonds_travaux)),
         "coproprietaires": {k: str(_d(v)) for k, v in soldes_coproprietaires.items() if _d(v) != 0},
         "fournisseurs": {k: str(_d(v)) for k, v in (fournisseurs or {}).items() if _d(v) != 0}}
    _ecrire(dossier(racine, copro) / "ouverture.json", o)
    return o


def ajouter_facture(racine: Path, copro: str, fournisseur: str, jour: date, montant, compte: str,
                    libelle: str, poste: str | None = None, cle: str | None = None,
                    operation: str | None = None) -> dict:
    """Une facture reçue : la charge est constatée à sa date, qu'elle soit payée ou non."""
    if not fournisseur.strip():
        raise ComptaInvalide("Indiquer le fournisseur")
    if not str(compte).startswith("6") or libelle_compte(str(compte)) == str(compte):
        raise ComptaInvalide(f"Compte de charge inconnu : {compte}")
    m = _d(montant)
    if m <= 0:
        raise ComptaInvalide("Le montant d'une facture est positif (un avoir se saisit à part)")
    verifier_ouvert(racine, copro, jour)
    fac = charger(racine, copro)["factures"]
    f = {"id": f"F{len(fac) + 1:04d}", "fournisseur": fournisseur.strip()[:60], "date": jour.isoformat(),
         "montant": str(m), "compte": str(compte), "libelle": libelle.strip()[:120], "poste": poste, "cle": cle,
         "operation": operation}
    _ecrire(dossier(racine, copro) / "factures.json", fac + [f])
    return f


def affecter_depense(racine: Path, copro: str, op_id: str, *, facture: str | None = None,
                     compte: str | None = None, fournisseur: str | None = None, poste: str | None = None,
                     cle: str | None = None, operation: str | None = None) -> dict:
    """Explique un débit du relevé : soit le règlement d'une facture saisie, soit une
    dépense payée directement (frais bancaires, petit achat) avec son compte de charge."""
    dep = charger(racine, copro)["depenses"]
    if facture:
        a = {"facture": facture}
    elif compte:
        if not str(compte).startswith("6"):
            raise ComptaInvalide("Une dépense directe va dans un compte de charge (classe 6)")
        a = {"compte": str(compte), "fournisseur": (fournisseur or "").strip()[:60] or None, "poste": poste,
             "cle": cle, "operation": operation}
    else:
        raise ComptaInvalide("Indiquer la facture réglée ou le compte de charge")
    dep[op_id] = a
    _ecrire(dossier(racine, copro) / "depenses.json", dep)
    return a


def enregistrer_budget(racine: Path, copro: str, exercice: int, postes: list[dict]) -> list[dict]:
    """Le budget d'un exercice, poste par poste ({libelle, cle, montant, compte?}) : celui voté pour
    l'exercice en cours, ou celui à soumettre au vote. Il alimente les colonnes « budget » des annexes."""
    propres = []
    for p in postes:
        m = _d(p.get("montant") or 0)
        if m < 0:
            raise ComptaInvalide(f"Montant négatif pour « {p.get('libelle')} »")
        propres.append({"libelle": str(p["libelle"])[:120], "cle": str(p["cle"]), "montant": str(m),
                        **({"compte": str(p["compte"])} if p.get("compte") else {})})
    tous = charger(racine, copro)["budgets"]
    tous[str(int(exercice))] = propres
    _ecrire(dossier(racine, copro) / "budgets.json", tous)
    return propres


def voter_operation(racine: Path, copro: str, libelle: str, cle: str, montant, vote_le: date,
                    nature: str = "travaux", a_recevoir="0") -> dict:
    """Travaux de l'article 14-2 ou opération exceptionnelle votés en AG, hors budget prévisionnel.
    Les factures, dépenses et appels qui s'y rattachent alimentent les annexes 4 et 5.
    a_recevoir : subventions et emprunts accordés mais pas encore reçus (annexe 5, colonne F)."""
    if not libelle.strip():
        raise ComptaInvalide("Indiquer l'objet des travaux ou de l'opération")
    m, r = _d(montant), _d(a_recevoir or 0)
    if m <= 0 or r < 0:
        raise ComptaInvalide("Le montant voté est positif")
    ops = charger(racine, copro)["operations_votees"]
    o = {"id": f"OPV{len(ops) + 1:03d}", "libelle": libelle.strip()[:120], "cle": cle, "montant_vote": str(m),
         "vote_le": vote_le.isoformat(), "nature": nature, "a_recevoir": str(r), "cloturee_le": None}
    _ecrire(dossier(racine, copro) / "operations_votees.json", ops + [o])
    return o


def cloturer_operation(racine: Path, copro: str, op_id: str, jour: date) -> dict:
    """Travaux terminés et réglés, comptes de l'opération approuvés : elle sort de l'annexe 5."""
    ops = charger(racine, copro)["operations_votees"]
    for o in ops:
        if o["id"] == op_id:
            o["cloturee_le"] = jour.isoformat()
            _ecrire(dossier(racine, copro) / "operations_votees.json", ops)
            return o
    raise ComptaInvalide(f"Opération inconnue : {op_id}")


def budgets(fiche: dict, racine: Path, copro: str) -> dict[int, list[dict]]:
    """Les budgets connus, par exercice : ceux enregistrés, et celui de la fiche pour son exercice."""
    res = {int(k): v for k, v in charger(racine, copro)["budgets"].items()}
    bp = fiche.get("budget_previsionnel") or {}
    if bp.get("exercice") and int(bp["exercice"]) not in res:
        res[int(bp["exercice"])] = bp.get("postes", [])
    return res


# --------------------------------------------------------------------------- #
# Journal
# --------------------------------------------------------------------------- #
def _ecriture(jour: str, libelle: str, piece: str, lignes: list[tuple[str, Decimal, Decimal]], source: str) -> dict:
    deb = sum((l[1] for l in lignes), ZERO)   # une ligne : (compte, débit, crédit[, {"cle", "operation"}])
    cred = sum((l[2] for l in lignes), ZERO)
    if deb != cred:
        raise ComptaInvalide(f"Écriture déséquilibrée ({piece}) : {deb} ≠ {cred}")
    return {"date": jour, "libelle": libelle, "piece": piece, "source": source,
            "lignes": [{"compte": l[0], "debit": l[1], "credit": l[2],
                        **({k: v for k, v in l[3].items() if v} if len(l) > 3 and l[3] else {})}
                       for l in lignes if l[1] or l[2]]}


def _rubrique_compte(rubrique: str) -> tuple[str, str]:
    """(compte copropriétaire, compte de contrepartie) pour une rubrique d'appel."""
    if rubrique == "fonds_travaux" or "fonds de travaux" in _norm(rubrique):
        return "4505", "105"
    return "4501", "701"


def _cles_des_rubriques(fiche: dict) -> dict[str, str]:
    """Libellé et identifiant d'une rubrique d'appel -> sa clé de répartition."""
    try:
        from fiche_copro import rubriques
        return {k: r["cle"] for r in rubriques(fiche) for k in (r["libelle"], r["id"])}
    except (KeyError, TypeError, ValueError):
        return {}


def journal(fiche: dict, sources: dict) -> list[dict]:
    """sources = {"ouverture", "dues", "ajustements", "operations", "rapprochement",
    "factures", "depenses"} — le journal complet, trié par date."""
    E = []
    cles_rub = _cles_des_rubriques(fiche)
    o = sources.get("ouverture")
    debut = o["date"] if o else ""       # ce qui précède la reprise est déjà dans les soldes d'ouverture
    if o:
        lignes = [("512", _d(o["banque"]), ZERO) if _d(o["banque"]) >= 0 else ("512", ZERO, -_d(o["banque"]))]
        for cid, s in o["coproprietaires"].items():
            s = _d(s)
            lignes.append((tiers("4501", cid), s, ZERO) if s > 0 else (tiers("4501", cid), ZERO, -s))
        for f, s in o.get("fournisseurs", {}).items():
            lignes.append((tiers("401", f), ZERO, _d(s)))
        lignes.append(("105", ZERO, _d(o["fonds_travaux"])))
        ecart = sum((l[1] - l[2] for l in lignes), ZERO)
        if ecart:            # ce que les soldes repris n'expliquent pas : à justifier, pas à cacher
            lignes.append(("471", ZERO, ecart) if ecart > 0 else ("471", -ecart, ZERO))
        E.append(_ecriture(o["date"], "Soldes d'ouverture", "AN", lignes, "ouverture"))

    for e in sources.get("dues", []):
        if e["type"] != "appel" or e["date"] < debut:
            continue
        lignes = []
        for x in e["detail"]:
            cpt, contre = _rubrique_compte(x["rubrique"])
            lignes += [(tiers(cpt, e["coproprietaire"]), _d(x["montant"]), ZERO),
                       (contre, ZERO, _d(x["montant"]), {"cle": cles_rub.get(x["rubrique"])})]
        E.append(_ecriture(e["date"], e["libelle"], e["id"], lignes, "appel"))

    for a in sources.get("ajustements", []):
        m = _d(a["montant"])
        if a["nature"] == "solde_anterieur" or a["date"] < debut:
            continue                          # repris par les soldes d'ouverture
        cpt, contre = AJUSTEMENTS["avoir" if m < 0 else a["nature"]]
        t = tiers(cpt, a["coproprietaire"])
        tag = {"operation": a.get("operation")}
        lignes = [(t, m, ZERO), (contre, ZERO, m, tag)] if m > 0 else [(contre, -m, ZERO, tag), (t, ZERO, -m)]
        E.append(_ecriture(a["date"], a["libelle"], a["id"], lignes, "ajustement"))

    factures = {f["id"]: f for f in sources.get("factures", [])}
    for f in factures.values():
        if f["date"] < debut:
            continue                          # une facture antérieure non payée se reprend en fournisseur
        m = _d(f["montant"])
        E.append(_ecriture(f["date"], f"{f['fournisseur']} — {f['libelle']}", f["id"],
                           [(f["compte"], m, ZERO, {"cle": f.get("cle"), "operation": f.get("operation")}),
                            (tiers("401", f["fournisseur"]), ZERO, m)], "facture"))

    rap = {r["operation"]: r for r in sources.get("rapprochement", [])}
    dep = sources.get("depenses", {})
    for op in sources.get("operations", []):
        if op["date"] < debut:
            continue
        m = _d(op["montant"])
        r = rap.get(op["id"], {})
        piece = op["id"]
        if r.get("statut") in ("automatique", "confirme") and r.get("parts"):
            lignes = [("512", m, ZERO) if m > 0 else ("512", ZERO, -m)]
            for p in r["parts"]:
                pm, t = _d(p["montant"]), tiers("4501", p["coproprietaire"])
                lignes.append((t, ZERO, pm) if pm > 0 else (t, -pm, ZERO))
            E.append(_ecriture(op["date"], op["libelle"], piece, lignes, "banque"))
            continue
        if m < 0 and op["id"] in dep:
            a = dep[op["id"]]
            if a.get("facture") in factures:
                contre = tiers("401", factures[a["facture"]]["fournisseur"])
            elif a.get("compte"):
                contre = a["compte"]
            else:
                contre = "471"
            E.append(_ecriture(op["date"], op["libelle"], piece,
                               [(contre, -m, ZERO, {"cle": a.get("cle"), "operation": a.get("operation")}
                                 if contre.startswith("6") else None),
                                ("512", ZERO, -m)], "banque"))
            continue
        # non expliquée : compte d'attente, pour que la banque tombe juste
        lignes = [("512", m, ZERO), ("471", ZERO, m)] if m > 0 else [("471", -m, ZERO), ("512", ZERO, -m)]
        E.append(_ecriture(op["date"], op["libelle"], piece, lignes, "attente"))
    for c in sorted(sources.get("clotures") or [], key=lambda x: x["exercice"]):
        E.append(ecriture_cloture(fiche, E, c))
    return sorted(E, key=lambda e: (e["date"], {"ouverture": 0, "cloture": 2}.get(e["source"], 1), e["piece"]))


# --------------------------------------------------------------------------- #
# Balance, grand livre, contrôles
# --------------------------------------------------------------------------- #
def balance(E: list[dict], du: str | None = None, au: str | None = None) -> dict[str, dict]:
    b: dict[str, dict] = defaultdict(lambda: {"debit": ZERO, "credit": ZERO})
    for e in E:
        if (du and e["date"] < du) or (au and e["date"] > au):
            continue
        for l in e["lignes"]:
            b[l["compte"]]["debit"] += l["debit"]
            b[l["compte"]]["credit"] += l["credit"]
    return {c: {**v, "solde": v["debit"] - v["credit"], "libelle": libelle_compte(c)} for c, v in sorted(b.items())}


def grand_livre(E: list[dict], compte: str) -> list[dict]:
    """Les mouvements d'un compte (ou de tous ses sous-comptes : '4501' donne 4501.CP01…)."""
    res, solde = [], ZERO
    for e in E:
        for l in e["lignes"]:
            if l["compte"] == compte or l["compte"].startswith(compte + "."):
                solde += l["debit"] - l["credit"]
                res.append({"date": e["date"], "piece": e["piece"], "libelle": e["libelle"], "compte": l["compte"],
                            "debit": l["debit"], "credit": l["credit"], "solde": solde})
    return res


def controles(E: list[dict], operations: list[dict], ouverture: dict | None,
              clotures: list[dict] | None = None) -> list[dict]:
    """Ce qui doit être vrai avant d'arrêter les comptes. Chaque écart est montré, jamais compensé."""
    b = balance(E)
    res = []
    td = sum((v["debit"] for v in b.values()), ZERO)
    tc = sum((v["credit"] for v in b.values()), ZERO)
    res.append({"controle": "Total des débits = total des crédits", "ok": td == tc, "detail": f"{td} / {tc}"})
    debut = ouverture["date"] if ouverture else ""
    banque_releve = (_d(ouverture["banque"]) if ouverture else ZERO) + sum(
        (_d(o["montant"]) for o in operations if o["date"] >= debut), ZERO)
    banque_compta = b.get("512", {}).get("solde", ZERO)
    res.append({"controle": "Compte 512 = solde du relevé", "ok": banque_compta == banque_releve,
                "detail": f"{banque_compta} / {banque_releve}"})
    attente = b.get("471", {}).get("solde", ZERO)
    nb = sum(1 for e in E if e["source"] == "attente")
    res.append({"controle": "Compte d'attente soldé", "ok": attente == 0 and nb == 0,
                "detail": f"{nb} opération(s) à affecter, solde {attente}"})
    if ouverture is None:
        res.append({"controle": "Soldes d'ouverture saisis", "ok": False,
                    "detail": "Reprendre la banque, les comptes des copropriétaires et le fonds de travaux"})
    for c in clotures or []:
        if not any(e["piece"] == f"CL{c['exercice']}" for e in E):
            continue                  # journal arrêté avant la clôture : rien à comparer
        ok = empreinte(E, c["au"]) == c["empreinte"]
        res.append({"controle": f"Exercice {c['exercice']} clos : comptes inchangés depuis la clôture", "ok": ok,
                    "detail": f"clos le {date.fromisoformat(c['cloture_le']):%d/%m/%Y}" if ok else
                    "une saisie datée de cet exercice a changé depuis la clôture : la retrouver et l'annuler, "
                    "ou rouvrir l'exercice"})
    return res


def etat(fiche: dict, racine_appels: Path, racine_data: Path, copro: str, au: date | None = None) -> dict:
    """Vue complète, à partir des données déjà tenues par Mitoyen."""
    import banque as B
    import impayes as I
    st = charger(racine_data, copro)
    ops = B.charger_operations(racine_data, copro)
    dues = I.echeances(racine_appels, racine_data, copro)
    rap = I.rapprocher(fiche, ops, dues, I.charger_affectations(racine_data, copro))
    E = journal(fiche, {"ouverture": st["ouverture"], "dues": dues, "ajustements": I.charger_ajustements(racine_data, copro),
                        "operations": ops, "rapprochement": rap, "factures": st["factures"], "depenses": st["depenses"],
                        "clotures": st["clotures"]})
    jour = (au or date.today()).isoformat()
    E = [e for e in E if e["date"] <= jour]
    return {"au": jour, "journal": E, "balance": balance(E),
            "controles": controles(E, [o for o in ops if o["date"] <= jour], st["ouverture"], st["clotures"])}


# --------------------------------------------------------------------------- #
# Étape 4 : clôture de l'exercice
# --------------------------------------------------------------------------- #
# Une fois les comptes approuvés en AG, les charges et produits courants de l'exercice sont
# répartis entre les copropriétaires : chacun supporte sa part des charges réelles, ses
# provisions appelées viennent en déduction, et l'écart (régularisation) reste sur son compte
# 4501. L'écriture de répartition, datée du dernier jour de l'exercice, solde les comptes de
# charges (6) et de produits (7) courants ; les comptes de bilan (1 à 5) continuent sur
# l'exercice suivant. Les travaux de l'article 14-2 et les opérations exceptionnelles
# suivent leur propre clôture (cloturer_operation). L'empreinte des comptes à la clôture
# signale toute saisie qui modifierait ensuite un exercice clos.
def ecriture_cloture(fiche: dict, E: list[dict], c: dict) -> dict:
    """L'écriture de répartition d'un exercice clos, calculée sur le journal (hors clôtures)."""
    import annexes
    du, au = c["du"], c["au"]
    defaut = annexes._cle_defaut(fiche)
    cpc = c.get("cle_par_compte") or {}
    comptes: dict[str, Decimal] = defaultdict(Decimal)
    for e in E:
        if not (du <= e["date"] <= au) or e["source"] in ("ouverture", "cloture"):
            continue
        for l in e["lignes"]:
            if l["compte"][0] in "67" and not annexes.exceptionnelle(l):
                comptes[l["compte"]] += l["debit"] - l["credit"]
    r = annexes.realise(fiche, E, du, au, cpc)
    lignes: list[tuple] = []
    for compte, net in sorted(comptes.items()):
        if net > 0:
            lignes.append((compte, ZERO, net))
        elif net < 0:
            lignes.append((compte, -net, ZERO))
    par_copro: dict[str, Decimal] = defaultdict(Decimal)
    for cle in fiche["cles_repartition"]:
        net = r["charges_cle"].get(cle, ZERO) - r["produits_cle"].get(cle, ZERO)
        for cp, m in annexes._parts_proprietaires(fiche, cle, net).items():
            par_copro[cp] += m
    for (cp, _cle), m in r["provisions_copro"].items():
        par_copro[cp] -= m
    for cp, m in sorted(par_copro.items()):
        t = tiers("4501", cp)
        if m > 0:
            lignes.append((t, m, ZERO))
        elif m < 0:
            lignes.append((t, ZERO, -m))
    return _ecriture(au, f"Répartition des charges de l'exercice {c['exercice']} (comptes approuvés le "
                         f"{date.fromisoformat(c['approuve_le']):%d/%m/%Y})", f"CL{c['exercice']}", lignes, "cloture")


def empreinte(E: list[dict], au: str) -> str:
    """Les soldes de tous les comptes au dernier jour d'un exercice, hors écritures de clôture."""
    import hashlib
    b = balance([e for e in E if e["date"] <= au and e["source"] != "cloture"])
    texte = ";".join(f"{c}:{v['debit']}:{v['credit']}" for c, v in sorted(b.items()))
    return hashlib.sha256(texte.encode()).hexdigest()[:16]


def derniere_cloture(racine: Path, copro: str) -> dict | None:
    cl = charger(racine, copro)["clotures"]
    return max(cl, key=lambda c: c["exercice"]) if cl else None


def verifier_ouvert(racine: Path, copro: str, jour: date) -> None:
    """Refuse une saisie datée d'un exercice clos."""
    c = derniere_cloture(racine, copro)
    if c and jour.isoformat() <= c["au"]:
        raise ComptaInvalide(f"L'exercice {c['exercice']} est clos (comptes approuvés le "
                             f"{date.fromisoformat(c['approuve_le']):%d/%m/%Y}) : une pièce datée du "
                             f"{jour:%d/%m/%Y} ne peut plus y entrer. Datez-la du jour de sa réception, "
                             "ou rouvrez l'exercice.")


def cloturer_exercice(fiche: dict, racine_appels: Path, racine_data: Path, copro: str, exercice: int,
                      approuve_le: date, aujourd_hui: date | None = None) -> dict:
    """Clôt l'exercice approuvé en AG. Refuse tant qu'un contrôle des annexes n'est pas vert."""
    import annexes
    N = int(exercice)
    jour = aujourd_hui or date.today()
    st = charger(racine_data, copro)
    if any(c["exercice"] == N for c in st["clotures"]):
        raise ComptaInvalide(f"L'exercice {N} est déjà clos")
    du, au = annexes.periode(fiche, N)
    if approuve_le.isoformat() <= au:
        raise ComptaInvalide("Les comptes s'approuvent en AG après la fin de l'exercice")
    if approuve_le > jour:
        raise ComptaInvalide("La date d'approbation ne peut pas être dans le futur")
    der = derniere_cloture(racine_data, copro)
    if der and der["exercice"] != N - 1:
        raise ComptaInvalide(f"Clôturez les exercices dans l'ordre : le dernier clos est {der['exercice']}")
    ouv = st["ouverture"]
    if not der and ouv and ouv["date"] <= annexes.periode(fiche, N - 1)[0]:
        raise ComptaInvalide(f"L'exercice {N - 1} est tenu dans Mitoyen : clôturez-le d'abord")
    res = annexes.calculer(fiche, racine_appels, racine_data, copro, N, jour)
    a_regler = [c["controle"] for c in res["controles"] if not c["ok"]]
    if a_regler:
        raise ComptaInvalide("Contrôles à régler avant de clore : " + " ; ".join(a_regler))
    E = journal_complet(fiche, racine_appels, racine_data, copro)
    cpc = annexes._cle_par_compte(budgets(fiche, racine_data, copro).get(N))
    a1 = res["annexes"][0]
    c = {"exercice": N, "du": du, "au": au, "approuve_le": approuve_le.isoformat(), "cloture_le": jour.isoformat(),
         "empreinte": empreinte(E, au), "cle_par_compte": cpc,
         "debiteurs": {n: str(m) for n, m in a1["listes"]["debiteurs"]},
         "crediteurs": {n: str(m) for n, m in a1["listes"]["crediteurs"]}}
    _ecrire(dossier(racine_data, copro) / "clotures.json", st["clotures"] + [c])
    _journaliser(racine_data, copro, {"action": "cloture", "exercice": N, "le": jour.isoformat()})
    return c


def rouvrir_exercice(racine: Path, copro: str, exercice: int, motif: str, aujourd_hui: date | None = None) -> None:
    """Rouvre le dernier exercice clos, pour corriger une erreur. La réouverture est tracée."""
    der = derniere_cloture(racine, copro)
    if not der or der["exercice"] != int(exercice):
        raise ComptaInvalide("Seul le dernier exercice clos peut être rouvert")
    if not (motif or "").strip():
        raise ComptaInvalide("Indiquez pourquoi l'exercice est rouvert : la raison est conservée")
    cl = [c for c in charger(racine, copro)["clotures"] if c["exercice"] != int(exercice)]
    _ecrire(dossier(racine, copro) / "clotures.json", cl)
    _journaliser(racine, copro, {"action": "reouverture", "exercice": int(exercice),
                                 "le": (aujourd_hui or date.today()).isoformat(), "motif": motif.strip()[:300]})


def _journaliser(racine: Path, copro: str, evenement: dict) -> None:
    f = dossier(racine, copro) / "clotures_journal.json"
    _ecrire(f, _lire(f, []) + [evenement])


def historique_clotures(racine: Path, copro: str) -> list[dict]:
    return _lire(dossier(racine, copro) / "clotures_journal.json", [])


def journal_complet(fiche: dict, racine_appels: Path, racine_data: Path, copro: str) -> list[dict]:
    """Le journal de toutes les données tenues par Mitoyen, clôtures comprises."""
    import banque as B
    import impayes as I
    st = charger(racine_data, copro)
    ops = B.charger_operations(racine_data, copro)
    dues = I.echeances(racine_appels, racine_data, copro)
    rap = I.rapprocher(fiche, ops, dues, I.charger_affectations(racine_data, copro))
    return journal(fiche, {"ouverture": st["ouverture"], "dues": dues,
                           "ajustements": I.charger_ajustements(racine_data, copro), "operations": ops,
                           "rapprochement": rap, "factures": st["factures"], "depenses": st["depenses"],
                           "clotures": st["clotures"]})
