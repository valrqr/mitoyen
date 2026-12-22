"""
obligations.py — Les obligations légales de l'immeuble, déduites de la fiche.

Le syndic bénévole ne connaît pas toutes ses obligations, et c'est ce qui l'expose. Mitoyen déduit
de la fiche celles qui s'appliquent à l'immeuble (âge, chauffage, ascenseur), demande une fois la
preuve de chacune (date de réalisation) et prévient avant chaque échéance.

Jamais de verdict juridique : « à vérifier » plutôt que « non conforme », et la source de chaque
règle. Chaque déclaration du syndic (« fait le… », « non concerné parce que… ») est datée et
conservée : c'est aussi sa trace de bonne gestion.

Règles retenues (sources vérifiées le 30/11/2026 ; textes à relire sur Légifrance) :
    - mise à jour annuelle du registre national des copropriétés, au plus tard deux mois après
      l'AG qui approuve les comptes (CCH, R. 711-10 ; ANIL) ;
    - fiche synthétique mise à jour chaque année (loi 1965, art. 8-2), à partir du registre ;
    - notification du procès-verbal d'AG dans le mois qui suit l'assemblée (loi 1965, art. 42) ;
    - assurance de responsabilité civile du syndicat (loi 1965, art. 9-1) ;
    - fonds de travaux pour les immeubles de plus de 10 ans (loi 1965, art. 14-2) ;
    - projet de plan pluriannuel de travaux pour les immeubles de plus de 15 ans (art. 14-2) ;
    - DPE collectif pour les permis de construire déposés avant le 1er janvier 2013, copropriétés
      de 50 lots au plus depuis le 1er janvier 2026 (CCH, L. 126-31 ; service-public.fr) ;
    - dossier technique amiante pour les permis délivrés avant le 1er juillet 1997 (CSP, R. 1334-29-5) ;
    - constat de risque d'exposition au plomb des parties communes pour les immeubles d'habitation
      construits avant le 1er janvier 1949, sans durée de validité (CSP, L. 1334-8) ;
    - ascenseur : contrat d'entretien et contrôle technique tous les cinq ans (CCH, R. 134-11) ;
    - chauffage collectif : entretien annuel de la chaudière ; individualisation des frais de
      chauffage selon la consommation (à vérifier au cas par cas) ;
    - carnet d'entretien de l'immeuble tenu à jour (loi 1965, art. 18).

Quand une obligation demande un vote, Mitoyen propose le projet de résolution, repris dans l'ordre du
jour type de l'AG (majorités vérifiées le 01/12/2026) :
    - DPE collectif : décision de le réaliser et choix du prestataire, article 24 ;
    - projet de plan pluriannuel de travaux : modalités d'élaboration, article 24 (son adoption, ensuite, article 25) ;
    - individualisation des frais de chauffage : pose des appareils et choix du prestataire, article 25
      (certaines sources indiquent l'article 24 : la majorité la plus exigeante évite tout risque d'annulation).

Stockage : data/<copro>/obligations.json (journal des déclarations, jamais réécrit).
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from fiche_copro import _alerte, ajouter_mois, total_budget
from dates import longue

# Période de construction de la fiche synthétique → (première année, dernière année possibles)
PERIODES = {
    "avant 1949": (1800, 1948), "1949 à 1960": (1949, 1960), "1961 à 1974": (1961, 1974),
    "1975 à 1993": (1975, 1993), "1994 à 2000": (1994, 2000), "2001 à 2010": (2001, 2010),
    "à partir de 2011": (2011, 2100),
}

STATUTS = {
    "en_retard": "En retard",
    "a_faire": "À faire",
    "a_verifier": "À vérifier",
    "a_jour": "À jour",
    "non_concerne": "Non concerné",
}
ORDRE = {"en_retard": 0, "a_faire": 1, "a_verifier": 2, "a_jour": 3, "non_concerne": 4}
DIAGNOSTICS = {"pppt", "dpe_collectif", "amiante", "plomb"}
ALIAS = {"plomb": ("plomb", "crep")}                    # identifiants possibles dans les diagnostics de la fiche     # déjà surveillés par l'échéancier quand ils sont dans la fiche


class DeclarationInvalide(ValueError):
    pass


# --------------------------------------------------------------------------- #
# Journal des déclarations
# --------------------------------------------------------------------------- #
def _fichier(racine: Path, copro: str) -> Path:
    return Path(racine) / copro / "obligations.json"


def journal(racine: Path, copro: str) -> list[dict]:
    f = _fichier(racine, copro)
    return json.loads(f.read_text(encoding="utf-8"))["journal"] if f.is_file() else []


def declarations(racine: Path, copro: str) -> dict[str, dict]:
    """La dernière déclaration de chaque obligation."""
    d = {}
    for x in journal(racine, copro):
        d[x["id"]] = x
    return d


def declarer(racine: Path, copro: str, id_: str, jour: date, fait_le: str | None = None,
             non_concerne: str | None = None, note: str = "", quand: datetime | None = None) -> dict:
    """Ajoute une déclaration datée : « fait le … » ou « non concerné : motif »."""
    if id_ not in {o["id"] for o in CATALOGUE}:
        raise DeclarationInvalide("Obligation inconnue")
    note = " ".join((note or "").split())[:300]
    if non_concerne is not None:
        motif = " ".join(non_concerne.split())[:300]
        if len(motif) < 5:
            raise DeclarationInvalide("Indiquez pourquoi l'immeuble n'est pas concerné : la raison est conservée")
        entree = {"id": id_, "type": "non_concerne", "motif": motif}
    else:
        try:
            d = date.fromisoformat(str(fait_le or ""))
        except ValueError:
            raise DeclarationInvalide("Indiquez la date à laquelle c'a été fait")
        if d > jour:
            raise DeclarationInvalide("La date est dans le futur")
        entree = {"id": id_, "type": "fait", "fait_le": d.isoformat()}
    entree.update(note=note, declare_le=(quand or datetime.now()).replace(microsecond=0).isoformat())
    j = journal(racine, copro) + [entree]
    f = _fichier(racine, copro)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"journal": j}, ensure_ascii=False, indent=1), encoding="utf-8")
    return entree


# --------------------------------------------------------------------------- #
# Ce que la fiche dit de l'immeuble
# --------------------------------------------------------------------------- #
def _annees(fiche: dict) -> tuple[int, int] | None:
    c = fiche["copropriete"]
    if c.get("annee_permis_construire"):
        a = int(c["annee_permis_construire"])
        return a, a
    return PERIODES.get(str(c.get("periode_construction") or "").strip())


def _avant(fiche: dict, annee: int) -> str:
    """oui | non | a_verifier : le permis de construire est-il antérieur à `annee` ?"""
    a = _annees(fiche)
    if not a:
        return "a_verifier"
    return "oui" if a[1] < annee else "non" if a[0] >= annee else "a_verifier"


def _age_plus_de(fiche: dict, ans: int, jour: date) -> str:
    return _avant(fiche, jour.year - ans + 1)


def _ascenseur(fiche: dict) -> dict | None:
    return next((e for e in fiche.get("equipements", [])
                 if "ascenseur" in (e.get("id", "") + e.get("libelle", "")).lower()), None)


def _chauffage_collectif(fiche: dict) -> str:
    ch = (fiche["copropriete"].get("chauffage") or "").lower()
    return "oui" if ch in ("collectif", "mixte") else "non" if ch in ("individuel", "aucun") else "a_verifier"


def _diagnostic(fiche: dict, id_: str) -> dict | None:
    ids = ALIAS.get(id_, (id_,))
    return next((d for d in fiche.get("diagnostics", []) if d.get("id") in ids), None)


def _ag_comptes(fiche: dict) -> date | None:
    v = (fiche.get("comptes_approuves") or {}).get("ag_approbation")
    return date.fromisoformat(str(v)) if v else None


def _date(v) -> date | None:
    return date.fromisoformat(str(v)) if v else None


def _derniere_ag(fiche: dict, ags: list | None, jour: date) -> date | None:
    """La dernière AG tenue : celle du module AG si elle est plus récente que la date de la fiche."""
    dates = [_date(a["date"]) for a in (ags or []) if str(a["date"]) <= jour.isoformat()]
    fiche_ag = _ag_comptes(fiche)
    return max([d for d in dates + [fiche_ag] if d], default=None)


def minimum_fonds_travaux(fiche: dict) -> Decimal:
    """Le plus élevé de 5 % du budget prévisionnel et, si un plan de travaux est adopté, de 2,5 % de son
    montant (loi du 10 juillet 1965, art. 14-2-1)."""
    mini = (total_budget(fiche) * Decimal("0.05")).quantize(Decimal("1"))
    pt = fiche.get("plan_travaux") or {}
    if pt.get("statut") == "adopte":
        plan = sum(Decimal(str(l.get("montant") or 0)) for l in pt.get("lignes", []))
        mini = max(mini, (plan * Decimal("0.025")).quantize(Decimal("1")))
    return mini


# --------------------------------------------------------------------------- #
# Le catalogue
# --------------------------------------------------------------------------- #
CATALOGUE = [
    {"id": "registre", "titre": "Mise à jour annuelle du registre des copropriétés",
     "source": "CCH, art. R. 711-10", "rythme": "Chaque année, dans les 2 mois après l'AG qui approuve les comptes"},
    {"id": "fiche_synthetique", "titre": "Fiche synthétique de la copropriété",
     "source": "Loi du 10 juillet 1965, art. 8-2", "rythme": "Chaque année, après la mise à jour du registre"},
    {"id": "pv_notifie", "titre": "Procès-verbal de l'AG notifié",
     "source": "Loi du 10 juillet 1965, art. 42", "rythme": "Dans le mois qui suit l'assemblée"},
    {"id": "assurance_rc", "titre": "Assurance de responsabilité civile du syndicat",
     "source": "Loi du 10 juillet 1965, art. 9-1", "rythme": "Contrat en cours, en permanence"},
    {"id": "fonds_travaux", "titre": "Cotisation au fonds de travaux",
     "source": "Loi du 10 juillet 1965, art. 14-2", "rythme": "Chaque année, au moins le minimum légal"},
    {"id": "pppt", "titre": "Projet de plan pluriannuel de travaux",
     "source": "Loi du 10 juillet 1965, art. 14-2", "rythme": "Tous les 10 ans"},
    {"id": "dpe_collectif", "titre": "DPE collectif",
     "source": "CCH, art. L. 126-31", "rythme": "Tous les 10 ans"},
    {"id": "amiante", "titre": "Dossier technique amiante des parties communes",
     "source": "Code de la santé publique, art. R. 1334-29-5", "rythme": "Une fois, puis tenu à jour"},
    {"id": "plomb", "titre": "Constat de risque d'exposition au plomb des parties communes",
     "source": "Code de la santé publique, art. L. 1334-8", "rythme": "Une fois, sans durée de validité"},
    {"id": "ascenseur_contrat", "titre": "Contrat d'entretien de l'ascenseur",
     "source": "CCH, art. R. 134-6", "rythme": "Contrat en cours, en permanence"},
    {"id": "ascenseur_controle", "titre": "Contrôle technique de l'ascenseur",
     "source": "CCH, art. R. 134-11", "rythme": "Tous les 5 ans"},
    {"id": "chaudiere", "titre": "Entretien annuel de la chaudière collective",
     "source": "Code de l'environnement, art. R. 224-41-4 et suivants", "rythme": "Chaque année"},
    {"id": "ifc", "titre": "Individualisation des frais de chauffage",
     "source": "CCH, art. L. 174-3 et R. 174-3 et suivants", "rythme": "Une fois, si l'immeuble y est soumis"},
    {"id": "carnet_entretien", "titre": "Carnet d'entretien de l'immeuble",
     "source": "Loi du 10 juillet 1965, art. 18", "rythme": "Tenu à jour ; Mitoyen conseille une relecture par an"},
]


def _res(o, concerne, pourquoi, statut, detail, echeance=None, decl=None):
    return {**o, "concerne": concerne, "pourquoi": pourquoi, "statut": statut, "statut_libelle": STATUTS[statut],
            "detail": detail, "echeance": echeance.isoformat() if echeance else None, "declaration": decl}


def _apres_ag(o, decl, ag, mois, jour, quoi):
    if not ag:
        return _res(o, "oui", "Toutes les copropriétés", "a_verifier",
                    "Date de l'AG d'approbation des comptes absente de la fiche (section comptes_approuves).", None, decl)
    limite = ajouter_mois(ag, mois)
    if decl and decl["type"] == "fait" and _date(decl["fait_le"]) >= ag:
        return _res(o, "oui", "Toutes les copropriétés", "a_jour", f"{quoi} le {longue(_date(decl['fait_le']))}.",
                    None, decl)
    statut = "en_retard" if jour > limite else "a_faire"
    return _res(o, "oui", "Toutes les copropriétés", statut,
                f"À faire avant le {longue(limite)} (AG du {longue(ag)}).", limite, decl)


def _par_diagnostic(o, fiche, concerne, pourquoi, decl, jour):
    d = _diagnostic(fiche, o["id"])
    if concerne == "non":
        return _res(o, "non", pourquoi, "non_concerne", pourquoi + ".", None, decl)
    if not d:
        return _res(o, concerne, pourquoi, "a_faire" if concerne == "oui" else "a_verifier",
                    "Absent de la liste des diagnostics de la fiche : ajoutez-le, avec sa date s'il existe.", None, decl)
    if not d.get("realise_le"):
        return _res(o, concerne, pourquoi, "a_faire" if concerne == "oui" else "a_verifier",
                    "Pas encore réalisé : à inscrire à l'ordre du jour de la prochaine AG.", None, decl)
    fait = _date(d["realise_le"])
    if d.get("validite_ans"):
        fin = ajouter_mois(fait, 12 * int(d["validite_ans"]))
        if fin < jour:
            return _res(o, concerne, pourquoi, "en_retard", f"Réalisé le {longue(fait)}, périmé depuis le {longue(fin)}.",
                        fin, decl)
        return _res(o, concerne, pourquoi, "a_jour", f"Réalisé le {longue(fait)}, valable jusqu'au {longue(fin)}.",
                    fin, decl)
    return _res(o, concerne, pourquoi, "a_jour", f"Réalisé le {longue(fait)}. À tenir à jour après chaque repérage ou travaux.",
                None, decl)


def _periodique(o, concerne, pourquoi, decl, mois, jour, inconnu):
    if concerne == "non":
        return _res(o, "non", pourquoi, "non_concerne", pourquoi + ".", None, decl)
    if not decl or decl["type"] != "fait":
        return _res(o, concerne, pourquoi, "a_verifier", inconnu, None, decl)
    fait = _date(decl["fait_le"])
    prochain = ajouter_mois(fait, mois)
    statut = "en_retard" if prochain < jour else "a_jour"
    return _res(o, concerne, pourquoi, statut,
                f"Fait le {longue(fait)} ; prochain avant le {longue(prochain)}.", prochain, decl)


def evaluer(fiche: dict, decls: dict[str, dict], jour: date, ags: list | None = None) -> list[dict]:
    """Chaque obligation avec : concerne (oui | non | a_verifier), pourquoi, statut, detail, échéance.
    ags : les AG du module AG (date), pour la notification du dernier procès-verbal."""
    ag = _ag_comptes(fiche)
    res = []
    for o in CATALOGUE:
        decl = decls.get(o["id"])
        i = o["id"]
        if decl and decl["type"] == "non_concerne":
            res.append(_res(o, "non", "Déclaré par le syndic", "non_concerne", f"Non concerné : {decl['motif']}",
                            None, decl))
            continue
        if i == "registre":
            res.append(_apres_ag(o, decl, ag, 2, jour, "Mis à jour"))
        elif i == "fiche_synthetique":
            res.append(_apres_ag(o, decl, ag, 2, jour, "Mise à jour"))
        elif i == "pv_notifie":
            res.append(_apres_ag(o, decl, _derniere_ag(fiche, ags, jour), 1, jour, "Notifié"))
        elif i == "assurance_rc":
            c = next((c for c in fiche.get("contrats", []) if "assurance" in c.get("objet", "").lower()), None)
            res.append(_res(o, "oui", "Toutes les copropriétés", "a_jour" if c else "a_faire",
                            f"Contrat « {c['objet']} » ({c['prestataire']}), échéance le {longue(_date(c['echeance']))}. "
                            "Vérifiez qu'il couvre la responsabilité civile du syndicat." if c else
                            "Aucun contrat d'assurance dans la fiche.", None, decl))
        elif i == "fonds_travaux":
            concerne = _age_plus_de(fiche, 10, jour)
            pourquoi = "Immeuble de plus de 10 ans"
            if concerne == "non":
                res.append(_res(o, "non", "Immeuble de moins de 10 ans", "non_concerne", "Immeuble de moins de 10 ans.",
                                None, decl))
                continue
            ft = fiche.get("fonds_travaux") or {}
            cot = Decimal(str(ft.get("cotisation_annuelle") or 0))
            mini = minimum_fonds_travaux(fiche)
            ok = cot >= mini
            note = (" Copropriétés de moins de 10 lots : l'AG peut décider à l'unanimité de ne pas le constituer."
                    if int(fiche["copropriete"].get("nb_lots_total") or 0) < 10 else "")
            res.append(_res(o, concerne, pourquoi, "a_jour" if ok else "a_faire" if concerne == "oui" else "a_verifier",
                            f"Cotisation annuelle de {cot:,.0f} € pour un minimum de {mini:,.0f} €.".replace(",", " ")
                            + note, None, decl))
        elif i == "pppt":
            res.append(_par_diagnostic(o, fiche, _age_plus_de(fiche, 15, jour), "Immeuble de plus de 15 ans", decl, jour))
        elif i == "dpe_collectif":
            c = _avant(fiche, 2013)
            res.append(_par_diagnostic(o, fiche, c, "Permis de construire déposé avant 2013" if c != "non"
                                       else "Permis de construire déposé depuis 2013", decl, jour))
        elif i == "amiante":
            a = _annees(fiche)
            c = "a_verifier" if not a else "oui" if a[1] < 1997 else "non" if a[0] > 1997 else "a_verifier"
            res.append(_par_diagnostic(o, fiche, c, "Permis de construire délivré avant le 1er juillet 1997" if c != "non"
                                       else "Permis de construire délivré après le 1er juillet 1997", decl, jour))
        elif i == "plomb":
            a = _annees(fiche)
            c = "a_verifier" if not a else "oui" if a[1] < 1949 else "non" if a[0] >= 1949 else "a_verifier"
            res.append(_par_diagnostic(o, fiche, c, "Immeuble d'habitation construit avant 1949" if c != "non"
                                       else "Immeuble construit après 1948", decl, jour))
        elif i == "ascenseur_contrat":
            a = _ascenseur(fiche)
            if not a:
                res.append(_res(o, "non", "Pas d'ascenseur", "non_concerne", "Pas d'ascenseur dans la fiche.", None, decl))
                continue
            c = next((c for c in fiche.get("contrats", []) if c.get("id") == a.get("contrat")), None)
            res.append(_res(o, "oui", "Immeuble avec ascenseur", "a_jour" if c else "a_faire",
                            f"Contrat « {c['objet']} » ({c['prestataire']})." if c else
                            "Aucun contrat d'entretien rattaché à l'ascenseur dans la fiche.", None, decl))
        elif i == "ascenseur_controle":
            a = _ascenseur(fiche)
            res.append(_periodique(o, "oui" if a else "non", "Immeuble avec ascenseur" if a else "Pas d'ascenseur",
                                   decl, 60, jour, "Date du dernier contrôle technique inconnue : indiquez-la."))
        elif i == "chaudiere":
            c = _chauffage_collectif(fiche)
            res.append(_periodique(o, c, "Chauffage collectif" if c != "non" else "Chauffage individuel",
                                   decl, 12, jour, "Date du dernier entretien inconnue : indiquez-la."))
        elif i == "ifc":
            c = _chauffage_collectif(fiche)
            if c == "non":
                res.append(_res(o, "non", "Chauffage individuel", "non_concerne", "Chauffage individuel.", None, decl))
            elif decl and decl["type"] == "fait":
                res.append(_res(o, c, "Chauffage collectif", "a_jour",
                                f"Individualisation en place depuis le {longue(_date(decl['fait_le']))}.", None, decl))
            else:
                res.append(_res(o, c, "Chauffage collectif", "a_verifier",
                                "Obligatoire si la consommation dépasse un seuil et si l'installation le permet "
                                "techniquement et économiquement : à vérifier avec un professionnel. Si l'immeuble "
                                "n'y est pas soumis, déclarez-le avec la raison.", None, decl))
        elif i == "carnet_entretien":
            res.append(_periodique(o, "oui", "Toutes les copropriétés", decl, 12, jour,
                                   "Date de la dernière mise à jour inconnue : relisez-le et indiquez la date."))
    res.sort(key=lambda x: ORDRE[x["statut"]])
    return res


def resume(liste: list[dict]) -> dict:
    """Pour le tableau de bord et, plus tard, le bulletin de santé."""
    concernees = [x for x in liste if x["statut"] != "non_concerne"]
    return {"total": len(concernees), "a_jour": sum(1 for x in concernees if x["statut"] == "a_jour"),
            "en_retard": sum(1 for x in concernees if x["statut"] == "en_retard"),
            "a_faire": sum(1 for x in concernees if x["statut"] == "a_faire"),
            "a_verifier": sum(1 for x in concernees if x["statut"] == "a_verifier")}


def alertes(fiche: dict, liste: list[dict], jour: date, horizon: int) -> list[dict]:
    """Pour l'échéancier : ce qui est en retard, ce qui tombe dans l'horizon, et un rappel global
    pour ce qui reste à vérifier. Les diagnostics déjà présents dans la fiche sont surveillés par
    l'échéancier lui-même : pas de double alerte."""
    res = []
    for x in liste:
        if x["id"] in DIAGNOSTICS and _diagnostic(fiche, x["id"]):
            continue
        ech = _date(x["echeance"])
        if x["statut"] == "en_retard":
            res.append(_alerte("obligation", x["titre"], x["detail"], ech or jour, jour, "urgent"))
        elif x["statut"] == "a_faire" and (ech is None or (ech - jour).days <= horizon):
            res.append(_alerte("obligation", x["titre"], x["detail"], ech, jour))
    n = sum(1 for x in liste if x["statut"] == "a_verifier")
    if n:
        res.append(_alerte("obligation", f"{n} obligation{'s' if n > 1 else ''} à vérifier",
                           "Mitoyen ne peut pas savoir seul si elles sont remplies : indiquez les dates ou les raisons.",
                           None, jour, "info"))
    return res


# --------------------------------------------------------------------------- #
# Les projets de résolution
# --------------------------------------------------------------------------- #
RESOLUTIONS = {
    "dpe_collectif": {
        "titre": "Réalisation du diagnostic de performance énergétique collectif et choix du prestataire",
        "texte": ("L'assemblée générale décide de faire réaliser le diagnostic de performance énergétique collectif "
                  "de l'immeuble et retient l'offre de [prestataire] pour un montant de [montant] € TTC, sur "
                  "présentation des devis joints à la convocation. Le diagnostic sera présenté à l'assemblée "
                  "générale qui suivra sa réalisation."),
        "majorite": "24", "source": "CCH, art. L. 126-31 ; loi du 10 juillet 1965, art. 24"},
    "pppt": {
        "titre": "Modalités d'élaboration du projet de plan pluriannuel de travaux",
        "texte": ("L'assemblée générale décide de faire élaborer le projet de plan pluriannuel de travaux de "
                  "l'immeuble et en confie l'élaboration à [prestataire], pour un montant de [montant] € TTC, sur "
                  "présentation des devis joints à la convocation. Le projet sera présenté à l'assemblée générale "
                  "qui suivra son élaboration, qui pourra l'adopter en tout ou partie à la majorité de l'article 25."),
        "majorite": "24", "source": "Loi du 10 juillet 1965, art. 14-2 et 24"},
    "ifc": {
        "titre": "Individualisation des frais de chauffage : pose des appareils et choix du prestataire",
        "texte": ("L'assemblée générale décide la pose d'appareils permettant d'individualiser les frais de "
                  "chauffage [compteurs d'énergie thermique ou répartiteurs] et retient l'offre de [prestataire] "
                  "pour un montant de [montant] € TTC, sur présentation des devis joints à la convocation. Les frais "
                  "d'installation sont des charges communes."),
        "majorite": "25", "source": "CCH, art. L. 174-3 ; majorité de l'article 25 (certaines sources : article 24)"},
}


def resolutions(liste: list[dict]) -> list[dict]:
    """Les résolutions à inscrire à la prochaine AG pour les obligations qui demandent un vote."""
    res = []
    for x in liste:
        r = RESOLUTIONS.get(x["id"])
        if r and x["statut"] in ("en_retard", "a_faire") or (r and x["id"] == "ifc" and x["statut"] == "a_verifier"):
            res.append({**r, "obligation": x["id"]})
    return res

