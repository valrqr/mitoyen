"""
mise_en_route.py — Créer la fiche d'une copropriété depuis l'interface, en six étapes.

Un syndic bénévole qui arrive n'a ni le temps ni l'envie d'écrire un fichier YAML. L'assistant
lui pose les questions dans l'ordre où il a les réponses sous la main :

    0. D'où partez-vous ?   A. reprise d'un syndic sortant · B. repartir de zéro · C. nouvelle copro
    1. L'immeuble           nom, adresse, numéro du registre, construction, chauffage
    2. Les lots             numéros, types, étages, tantièmes de chaque clé de répartition
    3. Les copropriétaires  noms, adresses électroniques, mode d'envoi, qui possède quel lot
    4. Le syndic            qui est syndic, dates du mandat, conseil syndical
    5. Budget et contrats   postes du budget voté, contrats en cours, fonds de travaux
    6. Vérifier et créer    contrôles de la fiche complète, puis création

Chaque étape est enregistrée dès qu'elle est validée, dans un brouillon :
data/_mise_en_route/<identifiant>.json. On peut s'arrêter et reprendre plus tard ; rien n'est
visible ailleurs tant que la copropriété n'est pas créée.

À la création, la fiche est écrite une seule fois dans config/<copro>.yaml. Ensuite, comme pour
toute copropriété, les modifications passent par le journal de fiche_edition.py.

Jamais de coordonnées bancaires ni de code d'accès dans l'assistant : l'IBAN du compte séparé
reste « à compléter » et se renseigne hors de ce formulaire.
"""

from __future__ import annotations

import json
import re
import secrets
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml

import fiche_copro

DOSSIER = "_mise_en_route"
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ID_BROUILLON = re.compile(r"^[a-f0-9]{24}$")
# Identifiants pris par les adresses de l'application (/app/connexion, /app/nouvelle…)
RESERVES = {"nouvelle", "connexion", "deconnexion", "statique", "aide", "demo", "api", "admin"}

DEPARTS = {
    "A": "Je reprends la gestion d'un syndic sortant",
    "B": "L'ancien syndic est parti sans rien transmettre",
    "C": "La copropriété est nouvelle",
}
ETAPES = [
    ("depart", "Point de départ"),
    ("immeuble", "L'immeuble"),
    ("lots", "Les lots"),
    ("coproprietaires", "Les copropriétaires"),
    ("syndic", "Le syndic"),
    ("budget", "Budget et contrats"),
    ("verifier", "Vérifier et créer"),
]
TYPES_LOT = ("appartement", "local_commercial", "cave", "parking", "garage", "autre")
CHAUFFAGES = ("individuel", "collectif")
PERIODES = ("avant 1949", "1949 à 1960", "1961 à 1974", "1975 à 1993", "1994 à 2000", "2001 à 2010",
            "après 2010")
MAX_LOTS = 80        # au-delà de 50 logements, Mitoyen n'est pas fait pour la copropriété
MAX_CLES = 6
MAX_LIGNES = 40      # postes du budget, contrats


class SaisieInvalide(ValueError):
    """Les erreurs d'une étape, lisibles par le syndic, champ par champ."""

    def __init__(self, erreurs: list[str]):
        super().__init__("; ".join(erreurs))
        self.erreurs = erreurs


# --------------------------------------------------------------------------- #
# Brouillon
# --------------------------------------------------------------------------- #
def _chemin(racine: Path, ident: str) -> Path:
    if not ID_BROUILLON.match(ident or ""):
        raise KeyError(ident)
    return Path(racine) / DOSSIER / f"{ident}.json"


def nouveau(racine: Path, proprietaire: str | None, maintenant: datetime | None = None) -> str:
    ident = secrets.token_hex(12)
    b = {"cree_le": (maintenant or datetime.now()).isoformat(timespec="seconds"),
         "proprietaire": proprietaire, "etapes": {}}
    _ecrire(racine, ident, b)
    return ident


def charger(racine: Path, ident: str, proprietaire: str | None) -> dict:
    f = _chemin(racine, ident)
    if not f.is_file():
        raise KeyError(ident)
    b = json.loads(f.read_text(encoding="utf-8"))
    if b.get("proprietaire") != proprietaire:
        raise KeyError(ident)
    return b


def _ecrire(racine: Path, ident: str, b: dict) -> None:
    f = _chemin(racine, ident)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(b, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    tmp.chmod(0o600)
    tmp.replace(f)


def enregistrer(racine: Path, ident: str, proprietaire: str | None, etape: str, valeurs: dict) -> dict:
    b = charger(racine, ident, proprietaire)
    b["etapes"][etape] = valeurs
    _ecrire(racine, ident, b)
    return b


def supprimer(racine: Path, ident: str, proprietaire: str | None) -> None:
    charger(racine, ident, proprietaire)
    _chemin(racine, ident).unlink()


def etape_suivante(b: dict) -> str:
    """La première étape pas encore faite (ou « verifier » si tout est rempli)."""
    for cle, _ in ETAPES[:-1]:
        if cle not in b["etapes"]:
            return cle
    return "verifier"


def accessible(b: dict, etape: str) -> bool:
    """Une étape s'ouvre quand toutes les précédentes sont faites."""
    ordre = [c for c, _ in ETAPES]
    if etape not in ordre:
        return False
    return all(c in b["etapes"] for c in ordre[:ordre.index(etape)])


# --------------------------------------------------------------------------- #
# Lecture des champs
# --------------------------------------------------------------------------- #
def _t(saisie: dict, nom: str, n: int = 200) -> str:
    v = " ".join(str(saisie.get(nom) or "").split())
    return v[:n]


def _entier(v, nom: str, erreurs: list[str], mini: int = 0, maxi: int = 10**7) -> int | None:
    v = str(v or "").strip().replace(" ", "").replace("\u202f", "").replace("\u00a0", "")
    if v == "":
        return None
    try:
        n = int(v)
    except ValueError:
        erreurs.append(f"{nom} : nombre entier attendu (« {v} »)")
        return None
    if not mini <= n <= maxi:
        erreurs.append(f"{nom} : doit être entre {mini} et {maxi}")
        return None
    return n


def _montant(v, nom: str, erreurs: list[str]) -> float | None:
    v = str(v or "").strip().replace(" ", "").replace("\u202f", "").replace("\u00a0", "").replace("€", "")
    if v == "":
        return None
    try:
        d = Decimal(v.replace(",", "."))
    except InvalidOperation:
        erreurs.append(f"{nom} : montant attendu (« {v} »)")
        return None
    if d < 0 or d > 10**7:
        erreurs.append(f"{nom} : montant hors limites")
        return None
    return float(d.quantize(Decimal("0.01")))


def _date(v, nom: str, erreurs: list[str]) -> str | None:
    v = str(v or "").strip()
    if not v:
        return None
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        erreurs.append(f"{nom} : date attendue")
        return None


def slug_propose(nom: str, existants: set[str]) -> str:
    t = unicodedata.normalize("NFD", nom.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    mots = [m for m in re.split(r"[^a-z0-9]+", t) if m]
    vides = {"residence", "copropriete", "immeuble", "le", "la", "les", "l", "du", "de", "des", "d"}
    utiles = [m for m in mots if m not in vides] or mots or ["copro"]
    base = "-".join(utiles)[:36].strip("-") or "copro"
    s, i = base, 2
    while s in existants or s in RESERVES:
        s, i = f"{base}-{i}", i + 1
    return s


# --------------------------------------------------------------------------- #
# Les étapes : chacune lit le formulaire et renvoie des valeurs propres, ou lève SaisieInvalide
# --------------------------------------------------------------------------- #
def lire_depart(saisie: dict) -> dict:
    d = _t(saisie, "depart", 1)
    if d not in DEPARTS:
        raise SaisieInvalide(["Choisissez votre point de départ"])
    return {"depart": d}


def lire_immeuble(saisie: dict, existants: set[str]) -> dict:
    e: list[str] = []
    nom, adresse = _t(saisie, "nom", 120), _t(saisie, "adresse", 200)
    if not nom:
        e.append("Nom de la copropriété : obligatoire (par exemple « Résidence Les Mimosas »)")
    if not adresse:
        e.append("Adresse de l'immeuble : obligatoire")
    immat = _t(saisie, "immatriculation", 20).upper() or None
    if immat and not re.fullmatch(r"[A-Z0-9]{2,3}-?[A-Z0-9]{3}-?[A-Z0-9]{3}", immat):
        e.append("Numéro d'immatriculation : format attendu comme AA1-234-567 (registre national)")
    periode = _t(saisie, "periode_construction", 20)
    if periode and periode not in PERIODES:
        e.append("Période de construction inconnue")
    chauffage = _t(saisie, "chauffage", 12) or "individuel"
    if chauffage not in CHAUFFAGES:
        e.append("Chauffage : individuel ou collectif")
    batiments = [b for b in re.split(r"[,;]\s*", _t(saisie, "batiments", 60)) if b] or ["A"]
    debut_ex = _t(saisie, "exercice_debut", 5) or "01-01"
    if not re.fullmatch(r"(0[1-9]|1[0-2])-01", debut_ex):
        e.append("Début de l'exercice : le premier jour d'un mois")
    slug = _t(saisie, "identifiant", 41).lower() or slug_propose(nom, existants)
    if not SLUG.match(slug):
        e.append("Identifiant : lettres minuscules, chiffres et tirets seulement")
    elif slug in existants or slug in RESERVES:
        e.append(f"Identifiant « {slug} » déjà pris : choisissez-en un autre")
    if e:
        raise SaisieInvalide(e)
    return {"nom": nom, "adresse": adresse, "immatriculation": immat,
            "date_reglement": _date(saisie.get("date_reglement"), "Date du règlement", e),
            "periode_construction": periode or None, "chauffage": chauffage,
            "batiments": batiments[:10], "exercice_debut": debut_ex,
            "personnel_employe": bool(saisie.get("personnel_employe")), "identifiant": slug}


def lire_lots(saisie: dict) -> dict:
    e: list[str] = []
    cles = []
    for i in range(1, MAX_CLES + 1):
        lib = _t(saisie, f"cle_{i}_libelle", 60)
        base = _entier(saisie.get(f"cle_{i}_base"), f"Base de la clé « {lib or i} »", e, 1, 10**6)
        if i == 1 and not lib:
            lib = "Charges générales"
        if not lib and base is None:
            continue
        if base is None:
            e.append(f"Clé « {lib} » : indiquez sa base (le total des tantièmes, souvent 1 000 ou 10 000)")
            continue
        cles.append({"id": "generales" if i == 1 else f"cle{i}", "libelle": lib, "base": base})
    lots = []
    vus = set()
    for i in range(1, MAX_LOTS + 1):
        num = _entier(saisie.get(f"lot_{i}_numero"), f"Ligne {i}, numéro du lot", e, 1, 99999)
        if num is None:
            continue
        if num in vus:
            e.append(f"Lot {num} : numéro en double")
            continue
        vus.add(num)
        typ = _t(saisie, f"lot_{i}_type", 20) or "appartement"
        if typ not in TYPES_LOT:
            e.append(f"Lot {num} : type inconnu")
        tant = {}
        for c in cles:
            n = _entier(saisie.get(f"lot_{i}_{c['id']}"), f"Lot {num}, tantièmes « {c['libelle']} »", e, 0, 10**6)
            if n:
                tant[c["id"]] = n
        if not tant.get("generales"):
            e.append(f"Lot {num} : tantièmes de charges générales manquants")
        lots.append({"numero": num, "type": typ, "desc": _t(saisie, f"lot_{i}_desc", 60) or None,
                     "etage": _entier(saisie.get(f"lot_{i}_etage"), f"Lot {num}, étage", e, -5, 60),
                     "tantiemes": tant})
    if not lots:
        e.append("Décrivez au moins un lot")
    for c in cles:
        total = sum(l["tantiemes"].get(c["id"], 0) for l in lots)
        if lots and total != c["base"]:
            e.append(f"Clé « {c['libelle']} » : les tantièmes des lots font {total}, la base indiquée est "
                     f"{c['base']}. Vérifiez l'état descriptif de division.")
    if sum(1 for l in lots if l["type"] == "appartement") > 50:
        e.append("Plus de 50 logements : Mitoyen est fait pour les copropriétés jusqu'à 50 logements")
    if e:
        raise SaisieInvalide(e)
    return {"cles": cles, "lots": sorted(lots, key=lambda l: l["numero"])}


def lire_coproprietaires(saisie: dict, lots: list[dict]) -> dict:
    e: list[str] = []
    copros = []
    for i in range(1, MAX_LOTS + 1):
        nom = _t(saisie, f"cp_{i}_nom", 120)
        email = _t(saisie, f"cp_{i}_email", 160).lower() or None
        if not nom:
            if email:
                e.append(f"Ligne {i} : nom manquant")
            continue
        if email and not EMAIL.match(email):
            e.append(f"{nom} : adresse électronique invalide")
        envoi = _t(saisie, f"cp_{i}_envoi", 10) or ("email" if email else "courrier")
        if envoi not in ("email", "courrier"):
            envoi = "courrier"
        if envoi == "email" and not email:
            e.append(f"{nom} : envoi par mail demandé, mais aucune adresse électronique")
        copros.append({"id": f"C{len(copros) + 1:02d}", "ligne": i, "nom": nom, "email": email, "envoi": envoi,
                       "grands_caracteres": bool(saisie.get(f"cp_{i}_grands_caracteres"))})
    if not copros:
        e.append("Indiquez au moins un copropriétaire")
    par_ligne = {c["ligne"]: c["id"] for c in copros}
    proprietaires = {}
    for l in lots:
        v = _entier(saisie.get(f"proprietaire_lot_{l['numero']}"), f"Lot {l['numero']}, propriétaire", e, 1, MAX_LOTS)
        if v is None:
            e.append(f"Lot {l['numero']} : choisissez son propriétaire")
        elif v not in par_ligne:
            e.append(f"Lot {l['numero']} : propriétaire inconnu")
        else:
            proprietaires[str(l["numero"])] = par_ligne[v]
    sans_lot = [c["nom"] for c in copros if c["id"] not in proprietaires.values()]
    if not e and sans_lot:
        e.append("Sans lot : " + ", ".join(sans_lot) + ". Attribuez-leur un lot ou retirez la ligne.")
    if e:
        raise SaisieInvalide(e)
    for c in copros:
        c.pop("ligne")
    return {"coproprietaires": copros, "proprietaires": proprietaires}


def lire_syndic(saisie: dict, copros: list[dict]) -> dict:
    e: list[str] = []
    ids = {c["id"] for c in copros}
    syndic = _t(saisie, "syndic", 4)
    if syndic not in ids:
        e.append("Choisissez le syndic bénévole parmi les copropriétaires")
    debut = _date(saisie.get("debut_mandat"), "Début du mandat", e)
    fin = _date(saisie.get("fin_mandat"), "Fin du mandat", e)
    if not debut or not fin:
        e.append("Indiquez les dates du mandat votées par l'AG (procès-verbal de désignation)")
    elif fin <= debut:
        e.append("La fin du mandat doit suivre son début")
    elif (date.fromisoformat(fin) - date.fromisoformat(debut)).days > fiche_copro.DUREE_MAX_MANDAT_ANS * 366:
        e.append("Le mandat du syndic ne peut pas dépasser 3 ans (décret du 17 mars 1967, art. 28, à vérifier sur Légifrance)")
    conseil = [c for c in (saisie.getlist("conseil") if hasattr(saisie, "getlist") else saisie.get("conseil") or [])
               if c in ids]
    mode = "cooperatif" if saisie.get("cooperatif") else "benevole"
    if e:
        raise SaisieInvalide(e)
    return {"syndic": syndic, "debut_mandat": debut, "fin_mandat": fin, "conseil": sorted(set(conseil)),
            "mode_gestion": mode}


def lire_budget(saisie: dict, cles: list[dict]) -> dict:
    e: list[str] = []
    ids_cles = {c["id"] for c in cles}
    exercice = _entier(saisie.get("exercice"), "Exercice du budget", e, 2020, 2100)
    if exercice is None:
        e.append("Indiquez l'année de l'exercice du budget voté")
    postes = []
    for i in range(1, MAX_LIGNES + 1):
        lib = _t(saisie, f"poste_{i}_libelle", 80)
        m = _montant(saisie.get(f"poste_{i}_montant"), f"Poste « {lib or i} »", e)
        if not lib and m is None:
            continue
        if not lib or m is None:
            e.append(f"Ligne {i} du budget : libellé et montant")
            continue
        cle = _t(saisie, f"poste_{i}_cle", 12) or "generales"
        postes.append({"libelle": lib, "cle": cle if cle in ids_cles else "generales", "montant": m})
    if not postes:
        e.append("Indiquez au moins un poste du budget prévisionnel voté")
    contrats = []
    for i in range(1, MAX_LIGNES + 1):
        objet = _t(saisie, f"contrat_{i}_objet", 100)
        if not objet:
            continue
        contrats.append({"id": f"CT{len(contrats) + 1:02d}", "objet": objet,
                         "prestataire": _t(saisie, f"contrat_{i}_prestataire", 100) or None,
                         "montant_annuel": _montant(saisie.get(f"contrat_{i}_montant"), f"Contrat « {objet} »", e),
                         "echeance": _date(saisie.get(f"contrat_{i}_echeance"), f"Contrat « {objet} », échéance", e),
                         "preavis_mois": _entier(saisie.get(f"contrat_{i}_preavis"), f"Contrat « {objet} », préavis",
                                                 e, 0, 24) or 0,
                         "tacite_reconduction": bool(saisie.get(f"contrat_{i}_tacite"))})
    cotisation = _montant(saisie.get("fonds_cotisation"), "Cotisation au fonds de travaux", e)
    total = sum(Decimal(str(p["montant"])) for p in postes)
    minimum = (total * fiche_copro.TAUX_MIN_FONDS_TRAVAUX).quantize(Decimal("0.01"))
    if cotisation is None:
        e.append(f"Cotisation annuelle au fonds de travaux : obligatoire, au moins 5 % du budget "
                 f"(ici {minimum} €)")
    elif Decimal(str(cotisation)) < minimum:
        e.append(f"Fonds de travaux : {cotisation} € est sous le minimum légal de {minimum} € (5 % du budget "
                 f"prévisionnel, loi du 10 juillet 1965, art. 14-2)")
    periodicite = _t(saisie, "periodicite", 12) or "trimestrielle"
    if periodicite not in ("trimestrielle",):
        periodicite = "trimestrielle"
    if e:
        raise SaisieInvalide(e)
    return {"exercice": exercice, "postes": postes, "contrats": contrats,
            "fonds_cotisation": cotisation, "periodicite": periodicite}


# --------------------------------------------------------------------------- #
# Retour au formulaire : les valeurs enregistrées, à plat, sous les noms des champs
# --------------------------------------------------------------------------- #
def a_plat(etape: str, b: dict) -> dict:
    v = b["etapes"].get(etape)
    if not v:
        return {}
    if etape == "depart":
        return dict(v)
    if etape == "immeuble":
        d = {k: v.get(k) or "" for k in ("nom", "adresse", "date_reglement", "periode_construction", "chauffage",
                                         "exercice_debut", "identifiant")}
        d["immatriculation"] = v.get("immatriculation") or ""
        d["batiments"] = ", ".join(v.get("batiments") or [])
        d["personnel_employe"] = "1" if v.get("personnel_employe") else ""
        return d
    if etape == "lots":
        d = {}
        for i, c in enumerate(v["cles"], 1):
            d[f"cle_{i}_libelle"], d[f"cle_{i}_base"] = c["libelle"], c["base"]
        ids = {c["id"]: i for i, c in enumerate(v["cles"], 1)}
        for i, l in enumerate(v["lots"], 1):
            d.update({f"lot_{i}_numero": l["numero"], f"lot_{i}_type": l["type"], f"lot_{i}_desc": l["desc"] or "",
                      f"lot_{i}_etage": "" if l["etage"] is None else l["etage"]})
            for cid, n in l["tantiemes"].items():
                d[f"lot_{i}_{cid}"] = n
        d["_lignes"] = len(v["lots"])
        return d
    if etape == "coproprietaires":
        d = {}
        ligne = {}
        for i, c in enumerate(v["coproprietaires"], 1):
            ligne[c["id"]] = i
            d.update({f"cp_{i}_nom": c["nom"], f"cp_{i}_email": c["email"] or "", f"cp_{i}_envoi": c["envoi"],
                      f"cp_{i}_grands_caracteres": "1" if c.get("grands_caracteres") else ""})
        for num, cid in v["proprietaires"].items():
            d[f"proprietaire_lot_{num}"] = ligne.get(cid, "")
        d["_lignes"] = len(v["coproprietaires"])
        return d
    if etape == "syndic":
        return {"syndic": v["syndic"], "debut_mandat": v["debut_mandat"], "fin_mandat": v["fin_mandat"],
                "conseil": v["conseil"], "cooperatif": "1" if v["mode_gestion"] == "cooperatif" else ""}
    if etape == "budget":
        d = {"exercice": v["exercice"], "fonds_cotisation": v["fonds_cotisation"], "periodicite": v["periodicite"]}
        for i, p in enumerate(v["postes"], 1):
            d.update({f"poste_{i}_libelle": p["libelle"], f"poste_{i}_cle": p["cle"], f"poste_{i}_montant": p["montant"]})
        for i, c in enumerate(v["contrats"], 1):
            d.update({f"contrat_{i}_objet": c["objet"], f"contrat_{i}_prestataire": c["prestataire"] or "",
                      f"contrat_{i}_montant": "" if c["montant_annuel"] is None else c["montant_annuel"],
                      f"contrat_{i}_echeance": c["echeance"] or "", f"contrat_{i}_preavis": c["preavis_mois"],
                      f"contrat_{i}_tacite": "1" if c["tacite_reconduction"] else ""})
        d["_postes"], d["_contrats"] = len(v["postes"]), len(v["contrats"])
        return d
    return {}


# --------------------------------------------------------------------------- #
# Assemblage, vérification, création
# --------------------------------------------------------------------------- #
def _dates_exigibilite(debut_ex: str) -> list[str]:
    m0 = int(debut_ex[:2])
    return [f"{(m0 - 1 + 3 * k) % 12 + 1:02d}-01" for k in range(4)]


def _fin_exercice(debut_ex: str) -> str:
    m0 = int(debut_ex[:2])
    m_fin = (m0 - 2) % 12 + 1
    jours = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}
    return f"{m_fin:02d}-{jours[m_fin]:02d}"


def assembler(b: dict) -> dict:
    """La fiche complète, au format de config/<copro>.yaml, avec des valeurs par défaut prudentes."""
    et = b["etapes"]
    im, lo, cp, sy, bu = et["immeuble"], et["lots"], et["coproprietaires"], et["syndic"], et["budget"]
    lots = []
    for l in lo["lots"]:
        lots.append({"numero": l["numero"], "type": l["type"], "desc": l["desc"], "etage": l["etage"],
                     "proprietaire": cp["proprietaires"][str(l["numero"])], "tantiemes": dict(l["tantiemes"])})
    coproprietaires = []
    for c in cp["coproprietaires"]:
        d = {"id": c["id"], "nom": c["nom"], "email": c["email"], "envoi": c["envoi"]}
        if c.get("grands_caracteres"):
            d["grands_caracteres"] = True
        coproprietaires.append(d)
    ex = bu["exercice"]
    jj = lambda s: date.fromisoformat(s) if s else None  # noqa: E731
    fiche = {
        "version_schema": 1,
        "copropriete": {
            "nom": im["nom"], "adresse": im["adresse"], "immatriculation_registre": im["immatriculation"],
            "destination": "residentielle", "date_reglement": jj(im["date_reglement"]),
            "nb_lots_principaux": sum(1 for l in lots if l["type"] == "appartement"),
            "nb_lots_total": len(lots), "batiments": im["batiments"],
            "periode_construction": im["periode_construction"], "chauffage": im["chauffage"],
            "energie_chauffage_collectif": None, "personnel_employe": im["personnel_employe"],
            "siret_syndicat": None,
        },
        "gouvernance": {
            "mode_gestion": sy["mode_gestion"],
            "syndic": {"coproprietaire_id": sy["syndic"], "debut_mandat": jj(sy["debut_mandat"]),
                       "fin_mandat": jj(sy["fin_mandat"])},
            "conseil_syndical": sy["conseil"],
            "exercice": {"debut": im["exercice_debut"], "fin": _fin_exercice(im["exercice_debut"])},
            "ag_annuelle_delai_mois": 6,
        },
        "cles_repartition": {c["id"]: {"libelle": c["libelle"], "base": c["base"]} for c in lo["cles"]},
        "coproprietaires": coproprietaires,
        "lots": lots,
        "equipements": [],
        "contrats": [dict(c, echeance=jj(c["echeance"])) for c in bu["contrats"]],
        "budget_previsionnel": {"exercice": ex, "postes": bu["postes"]},
        "vie_immeuble": [],
        "reglement": {"activite_commerciale_interdite": False, "meubles_tourisme": "non_precise"},
        "recouvrement": {"seuil": 5, "rappel_jours": 15, "relance_jours": 30, "mise_en_demeure_jours": 45,
                         "intervalle_min_jours": 15},
        "fonds_travaux": {"cle": "generales", "cotisation_annuelle": bu["fonds_cotisation"]},
        "seuils": {"consultation_conseil_syndical": None, "mise_en_concurrence": None,
                   "delegation_conseil_syndical": {"active": False, "plafond_par_depense": None}},
        "appels_de_fonds": {
            "periodicite": bu["periodicite"], "dates_exigibilite": _dates_exigibilite(im["exercice_debut"]),
            "envoi_jours_avant": 21,
            # Coordonnées bancaires : jamais saisies dans l'assistant (à compléter hors formulaire)
            "compte_separe": {"titulaire": f"Syndicat des copropriétaires {im['nom']}", "iban": "à compléter",
                              "bic": "à compléter", "ics": None},
            "reference_virement": f"{im['identifiant'].upper()[:12]}-{{exercice}}-T{{trimestre}}-{{coproprietaire}}",
        },
        "diagnostics": [
            {"id": "pppt", "libelle": "Projet de plan pluriannuel de travaux", "realise_le": None, "validite_ans": 10},
            {"id": "dpe_collectif", "libelle": "DPE collectif", "realise_le": None, "validite_ans": 10},
            {"id": "amiante", "libelle": "Dossier technique amiante", "realise_le": None, "validite_ans": None},
        ],
        "modules_actifs": ["memoire_documentaire", "appels_de_fonds", "relances_impayes", "preparation_ag",
                           "echeancier_legal", "devis_travaux"],
    }
    return fiche


def verifier(b: dict) -> dict:
    """Contrôles de la fiche complète, et ce qu'il reste à faire selon le point de départ."""
    fiche = assembler(b)
    r = fiche_copro.valider(fiche)
    return {"fiche": fiche, "erreurs": r.erreurs, "alertes": r.alertes,
            "a_faire": a_faire_apres(b["etapes"]["depart"]["depart"], b)}


def a_faire_apres(depart: str, b: dict) -> list[dict]:
    """La liste de ce que le syndic fera dans Mitoyen une fois la copropriété créée."""
    communs = [
        {"quoi": "Coordonnées du compte bancaire séparé du syndicat",
         "pourquoi": "Elles figurent sur les avis d'appel de fonds. Elles ne se saisissent pas dans cet assistant."},
        {"quoi": "Dates des diagnostics (amiante, DPE collectif, plan pluriannuel de travaux)",
         "pourquoi": "Rubrique Obligations : Mitoyen calcule les échéances à partir de ces dates."},
    ]
    if depart == "A":
        propres = [
            {"quoi": "Demander le dossier de transmission à l'ancien syndic",
             "pourquoi": "Il doit remettre les fonds, l'état des comptes et les archives dans des délais fixés par la "
                         "loi du 10 juillet 1965 (art. 18-2) : à vérifier sur Légifrance."},
            {"quoi": "Reprendre les soldes de l'ancien syndic",
             "pourquoi": "Comptabilité, onglet Ouverture : soldes des copropriétaires, fonds de travaux, fournisseurs."},
        ]
    elif depart == "B":
        propres = [
            {"quoi": "Retrouver le règlement de copropriété et l'état descriptif de division",
             "pourquoi": "Copie au service de la publicité foncière, ou auprès du notaire d'une vente récente."},
            {"quoi": "Consulter la fiche de la copropriété au registre national",
             "pourquoi": "Numéro d'immatriculation et dernier syndic déclaré, sur registre-coproprietes.gouv.fr."},
            {"quoi": "Contacter la banque du syndicat",
             "pourquoi": "Relevés et solde du compte séparé : ils permettent de reconstituer les comptes."},
            {"quoi": "Demander aux copropriétaires leurs derniers appels de fonds payés",
             "pourquoi": "Pour reconstituer les soldes de chacun dans l'onglet Ouverture de la comptabilité."},
        ]
    else:
        propres = [
            {"quoi": "Ouvrir le compte bancaire séparé au nom du syndicat",
             "pourquoi": "Obligatoire pour un syndic bénévole aussi (loi du 10 juillet 1965, art. 18) : à vérifier."},
            {"quoi": "Immatriculer la copropriété au registre national, si ce n'est pas fait",
             "pourquoi": "Souvent fait par le notaire lors de la mise en copropriété : à vérifier avec lui."},
            {"quoi": "Assurance de l'immeuble et premier budget",
             "pourquoi": "À faire voter à la première assemblée générale."},
        ]
    return propres + communs


def creer(b: dict, dossier_config: Path) -> str:
    """Écrit config/<copro>.yaml une seule fois. Refuse si la fiche est incohérente ou si
    l'identifiant est déjà pris."""
    v = verifier(b)
    if v["erreurs"]:
        raise SaisieInvalide(v["erreurs"])
    slug = b["etapes"]["immeuble"]["identifiant"]
    if not SLUG.match(slug):
        raise SaisieInvalide(["Identifiant de la copropriété invalide"])
    dossier_config = Path(dossier_config)
    dossier_config.mkdir(parents=True, exist_ok=True)
    cible = dossier_config / f"{slug}.yaml"
    entete = (f"# Fiche de la copropriété {v['fiche']['copropriete']['nom']}\n"
              f"# Créée le {date.today().strftime('%d/%m/%Y')} par l'assistant de mise en route de Mitoyen.\n"
              f"# Ne pas modifier à la main : les changements se font dans l'interface (journal daté).\n")
    contenu = entete + yaml.safe_dump(v["fiche"], allow_unicode=True, sort_keys=False, width=110)
    try:
        with open(cible, "x", encoding="utf-8") as f:   # « x » : jamais d'écrasement
            f.write(contenu)
    except FileExistsError:
        raise SaisieInvalide([f"Une copropriété « {slug} » existe déjà"]) from None
    return slug
