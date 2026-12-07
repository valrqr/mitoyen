"""
convocation.py — La convocation à l'assemblée générale et tout ce qui doit l'accompagner,
préparées d'un coup pour tous les copropriétaires.

Pour chaque copropriétaire, un seul PDF :
    1. la lettre de convocation : date, heure, lieu, ordre du jour avec les projets de résolution,
       comment voter sans venir, où consulter les pièces justificatives des charges ;
    2. « L'AG en bref », ce que chaque résolution lui coûterait, son formulaire de vote par
       correspondance (décret du 17 mars 1967, art. 9) ;
    3. les pièces communes, jointes automatiquement d'après l'ordre du jour (décret, art. 11) :
       annexes comptables si l'AG approuve les comptes, projet de plan de travaux s'il est présenté,
       et le devis visé par chaque résolution de travaux.

Puis, selon le canal de chacun :
    - courrier : un lot postal (une page d'adresse, recto-verso) à envoyer en lettre recommandée ;
    - adresse électronique : un ZIP à déposer sur un service de lettre recommandée électronique.
      Un simple mail ne vaut pas notification d'une convocation.
Chaque convocation est inscrite au registre des envois, au statut « préparé ».

⚠️ Mise en forme indicative : la liste des pièces de l'article 11 dépend de l'ordre du jour.
À vérifier sur Légifrance ; ce n'est pas un conseil juridique, l'ADIL renseigne gratuitement.
"""

from __future__ import annotations

import csv
import re
import zipfile
from datetime import date
from pathlib import Path

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

CONSULTATION_DEFAUT = "sur rendez-vous auprès du syndic, dans les jours qui précèdent l'assemblée"


class ConvocationInvalide(ValueError):
    pass


def _e(t) -> str:
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _date_longue(d: date) -> str:
    return f"{JOURS[d.weekday()]} {d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]} {d.year}"


def _nom_fichier(texte: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_")
    return t[:40] or "document"


# --------------------------------------------------------------------------- #
# 1. Les pièces communes à joindre, d'après l'ordre du jour
# --------------------------------------------------------------------------- #
def approuve_les_comptes(r: dict) -> bool:
    return r.get("objet") == "comptes" or bool(re.search(r"approbation des comptes", r["titre"], re.I))


def presente_le_plan(r: dict) -> bool:
    return r.get("objet") == "plan" or bool(re.search(r"plan pluriannuel", r["titre"], re.I))


def pieces_communes(ag: dict) -> list[dict]:
    """Ce que l'ordre du jour impose de joindre, dans l'ordre des résolutions :
    [{"type": "annexes" | "plan" | "devis", "resolutions": [num], "dossier", "devis"}]."""
    pieces: list[dict] = []
    for r in ag["resolutions"]:
        if approuve_les_comptes(r):
            cle = ("annexes",)
            p = {"type": "annexes"}
        elif presente_le_plan(r):
            cle = ("plan",)
            p = {"type": "plan"}
        elif r.get("dossier") and r.get("devis"):
            cle = ("devis", r["dossier"], r["devis"])
            p = {"type": "devis", "dossier": r["dossier"], "devis": r["devis"]}
        else:
            continue
        deja = next((x for x in pieces if x["_cle"] == cle), None)
        if deja:
            deja["resolutions"].append(r["num"])
        else:
            pieces.append({**p, "_cle": cle, "resolutions": [r["num"]]})
    for p in pieces:
        del p["_cle"]
    return pieces


# --------------------------------------------------------------------------- #
# 2. La lettre de convocation
# --------------------------------------------------------------------------- #
def generer_lettre(fiche: dict, ag: dict, cid: str, documents: list[str], chemin: Path,
                   jour: date | None = None, lien_pieces: str | None = None,
                   renvois: dict[int, list[int]] | None = None) -> Path:
    """La lettre, adressée à un copropriétaire. documents : les intitulés des pièces jointes,
    dans l'ordre où elles suivent la lettre. renvois : {numéro de résolution: [numéros des pièces]}."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    import ag as assemblee
    import papier
    from avis_appel import ENCRE, FOND, GRIS, CanevasNumerote, fort, styles, tampon

    jour = jour or date.today()
    c = next((x for x in fiche["coproprietaires"] if x["id"] == cid), None)
    if not c:
        raise ConvocationInvalide(f"Copropriétaire inconnu : {cid}")
    au_courrier = papier.canal(fiche, cid, jour)["canal"] == "courrier"
    grand = bool(c.get("grands_caracteres"))
    S = styles(grand, au_courrier)
    taille = S["txt"].fontSize
    H = ParagraphStyle("conv_h", parent=S["txt"], fontName=S["titre"].fontName, fontSize=taille + 2,
                       leading=taille + 6, spaceBefore=8, spaceAfter=3, textColor=ENCRE, keepWithNext=1)
    RES = ParagraphStyle("conv_res", parent=S["txt"], fontName=S["titre"].fontName)
    NOTE = ParagraphStyle("conv_note", parent=S["petit"], textColor=GRIS)

    ident = fiche["copropriete"]
    sid = fiche["gouvernance"]["syndic"]["coproprietaire_id"]
    syndic = next(x for x in fiche["coproprietaires"] if x["id"] == sid)
    d = date.fromisoformat(ag["date"])
    cal = assemblee.calendrier(fiche, ag, jour)
    limite_vpc = date.fromisoformat(cal["limite_correspondance"])

    adresse = papier.adresse_postale(fiche, cid)
    expediteur = [f"<b>{_e(syndic['nom'])}</b>", f"Syndic de la {_e(ident['nom'])}"]
    if syndic.get("email"):
        expediteur.append(_e(syndic["email"]))
    blocs = Table([[Paragraph("<br/>".join(expediteur), S["petit"]),
                    Paragraph("<br/>".join(_e(l) for l in adresse), S["txt"])]],
                  colWidths=[92 * mm, 82 * mm])
    blocs.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))

    h = [blocs, Spacer(1, 8 * mm),
         Paragraph(f"Le {jour.day} {MOIS[jour.month - 1]} {jour.year}", S["droite"]), Spacer(1, 4 * mm),
         Paragraph(f"Convocation : {_e(ag['titre'].lower())}", S["titre"]), Spacer(1, 3 * mm),
         Paragraph("Madame, Monsieur,", S["txt"]), Spacer(1, 2 * mm),
         Paragraph(f"Vous êtes convoqué(e) à l'{_e(ag['titre'].lower())} des copropriétaires de la "
                   f"{_e(ident['nom'])}, qui se tiendra le "
                   f"{fort(f'{_date_longue(d)} à {_e(ag['heure'])}')}, {_e(ag['lieu'])}.", S["txt"])]
    if ag.get("visio"):
        h.append(Paragraph(f"Vous pouvez aussi y participer en visioconférence : {_e(ag['visio'])}. Prévenez le "
                           f"syndic au plus tard le {limite_vpc:%d/%m/%Y}.", S["txt"]))

    # Ordre du jour, avec les projets de résolution
    h.append(Paragraph("Ordre du jour", H))
    for r in ag["resolutions"]:
        lignes = [Paragraph(f"{r['num']}. {_e(r['titre'])}", RES)]
        if r.get("texte"):
            lignes.append(Paragraph(_e(r["texte"]), S["txt"]))
        note = assemblee.MAJORITES.get(r["majorite"], r["majorite"])
        pieces = (renvois or {}).get(r["num"])
        if pieces:
            note += " · voir " + ", ".join(f"document joint n° {i}" for i in pieces)
        lignes.append(Paragraph(_e(note), NOTE))
        h += [KeepTogether(lignes), Spacer(1, 2.5 * mm)]

    # Voter sans venir
    h.append(Paragraph("Si vous ne pouvez pas venir", H))
    h.append(Paragraph(f"Votez par correspondance avec le formulaire joint : il doit parvenir au syndic au plus "
                       f"tard le {fort(f'{limite_vpc:%d/%m/%Y}')}. Vous pouvez aussi donner pouvoir à la "
                       "personne de votre choix pour vous représenter ; une même personne ne peut pas recevoir "
                       "plus de trois pouvoirs, sauf exceptions prévues par la loi.", S["txt"]))

    # Pièces justificatives des charges
    if any(approuve_les_comptes(r) for r in ag["resolutions"]):
        consultation = ag.get("consultation_pieces") or CONSULTATION_DEFAUT
        texte = (f"Les pièces justificatives des charges de l'exercice peuvent être consultées "
                 f"{_e(consultation)}.")
        if lien_pieces:
            texte += f" Les dépenses et leurs justificatifs sont aussi en ligne : {_e(lien_pieces)}"
        h += [Paragraph("Consulter les justificatifs", H), Paragraph(texte, S["txt"])]

    # Pièces jointes
    if documents:
        liste = Table([[Paragraph("<br/>".join(f"{i}. {_e(t)}" for i, t in enumerate(documents, start=1)),
                                  S["txt"])]], colWidths=[174 * mm])
        liste.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), FOND), ("LEFTPADDING", (0, 0), (-1, -1), 10),
                                   ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
        h += [Paragraph("Documents joints", H), liste]

    h += [Spacer(1, 6 * mm), Paragraph("Je vous prie d'agréer, Madame, Monsieur, mes salutations distinguées.",
                                       S["txt"]),
          Spacer(1, 4 * mm), Paragraph(f"{_e(syndic['nom'])}, syndic", S["droite"])]

    chemin.parent.mkdir(parents=True, exist_ok=True)
    pied = f"{ident['nom']} – convocation à l'assemblée du {d:%d/%m/%Y}"
    SimpleDocTemplate(str(chemin), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=20 * mm,
                      bottomMargin=18 * mm, title="Convocation").build(
        h, canvasmaker=CanevasNumerote, onFirstPage=tampon(False, pied), onLaterPages=tampon(False, pied))
    return chemin


# --------------------------------------------------------------------------- #
# 3. Assembler et répartir par canal
# --------------------------------------------------------------------------- #
def assembler(fichiers: list[Path], chemin: Path) -> Path:
    from pypdf import PdfReader, PdfWriter
    ecrivain = PdfWriter()
    for f in fichiers:
        for p in PdfReader(str(f)).pages:
            ecrivain.add_page(p)
    with open(chemin, "wb") as f:
        ecrivain.write(f)
    return chemin


def preparer(fiche: dict, ag: dict, dossier: Path, personnels: dict[str, list[tuple[str, Path]]],
             communs: list[dict], racine_data: Path | None = None, copro: str | None = None,
             jour: date | None = None, lien_pieces: str | None = None) -> dict:
    """personnels : {cid: [(intitulé, PDF)]} propres à ce copropriétaire (AG en bref, sa part, formulaire).
    communs : [{"titre", "chemin", "resolutions"}] joints à toutes les convocations.
    Produit une convocation complète par copropriétaire, le lot postal et le ZIP des envois
    électroniques, et les inscrit au registre."""
    import shutil

    import papier
    jour = jour or date.today()
    dossier = Path(dossier)
    if dossier.exists():                       # nouvelle préparation : on repart de zéro
        shutil.rmtree(dossier)
    document = f"ag:{ag['id']}"
    if racine_data and copro:                  # les envois préparés et jamais partis sont remplacés
        registre = papier.charger_registre(racine_data, copro)
        garde = [e for e in registre if not (e["document"] == document and e["statut"] == "prepare")]
        if len(garde) != len(registre):
            papier.sauver_registre(racine_data, copro, garde)
    unitaires = dossier / "par_coproprietaire"
    unitaires.mkdir(parents=True, exist_ok=True)
    courrier, electronique, lignes = [], [], []
    for c in sorted(fiche["coproprietaires"], key=lambda x: x["nom"]):
        cid = c["id"]
        propres = personnels.get(cid, [])
        documents = [t for t, _ in propres] + [x["titre"] for x in communs]
        renvois: dict[int, list[int]] = {}
        for i, x in enumerate(communs, start=len(propres) + 1):
            for num in x.get("resolutions", []):
                renvois.setdefault(num, []).append(i)
        lettre = generer_lettre(fiche, ag, cid, documents, dossier / "_lettres" / f"lettre_{cid}.pdf", jour,
                                lien_pieces, renvois)
        complet = assembler([lettre, *(p for _, p in propres), *(x["chemin"] for x in communs)],
                            unitaires / f"convocation_{cid}_{_nom_fichier(c['nom'])}.pdf")
        lettre.unlink()
        canal = papier.canal(fiche, cid, jour)["canal"]
        (courrier if canal == "courrier" else electronique).append((cid, complet))
        lignes.append({"coproprietaire": cid, "nom": c["nom"],
                       "envoi": "lettre recommandée" if canal == "courrier" else "lettre recommandée électronique",
                       "email": (c.get("email") or "") if canal != "courrier" else "", "fichier": complet.name})

    titre = f"Convocation à l'assemblée du {date.fromisoformat(ag['date']):%d/%m/%Y}"
    resultat = {"nb_convocations": len(lignes), "dossier": str(dossier), "lot_postal": None, "zip_electronique": None,
                "documents_communs": [x["titre"] for x in communs], "destinataires": lignes}
    if courrier:
        lot = papier.preparer_lot(fiche, [{"coproprietaire": cid, "fichiers": [f]} for cid, f in courrier],
                                  dossier / "courrier", titre, document, racine_data, copro, jour)
        resultat["lot_postal"] = lot["pdf"]
        resultat["nb_courriers"] = lot["nb_courriers"]
    if electronique:
        zp = dossier / "recommande_electronique.zip"
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for _, f in electronique:
                z.write(f, f.name)
            z.writestr("LISEZMOI.txt", "Déposez chaque convocation sur votre service de lettre recommandée "
                                       "électronique, à l'adresse indiquée dans destinataires.csv.\n"
                                       "Un simple mail ne vaut pas notification d'une convocation.\n")
            with open(dossier / "destinataires.csv", "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=["coproprietaire", "nom", "email", "fichier"], delimiter=";")
                w.writeheader()
                for l in lignes:
                    if l["envoi"] != "lettre recommandée":
                        w.writerow({k: l[k] for k in ("coproprietaire", "nom", "email", "fichier")})
            z.write(dossier / "destinataires.csv", "destinataires.csv")
        resultat["zip_electronique"] = str(zp)
        if racine_data and copro:
            for cid, _ in electronique:
                e = papier.enregistrer_envoi(racine_data, copro, fiche, cid, document, "lre", jour,
                                             note="Préparé : déposer sur le service de recommandé électronique, "
                                                  "puis compléter la date de réception")
                papier.mettre_a_jour_envoi(racine_data, copro, e["id"], statut="prepare")
    try:
        (dossier / "_lettres").rmdir()
    except OSError:
        pass
    # Tout le dossier en un ZIP pour le syndic
    tout = dossier / f"convocations_{ag['id']}.zip"
    with zipfile.ZipFile(tout, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(dossier.rglob("*")):
            if f.is_file() and f != tout:
                z.write(f, f.relative_to(dossier))
    resultat["zip"] = str(tout)
    return resultat
