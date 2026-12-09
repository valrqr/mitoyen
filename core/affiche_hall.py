"""
affiche_hall.py — L'affiche permanente du hall : ce qui ne bouge pas, imprimé une fois.

    - la semaine de l'immeuble : jours de collecte (ordures, tri, verre) et passage du ménage ;
    - le QR code des signalements et les numéros d'urgence ;
    - les règles de vie en commun, tirées de la version en clair validée du règlement ;
    - le contact du syndic ;
    - avec au moins un meublé de tourisme déclaré : le rappel aux voyageurs, en anglais d'abord.

Ce qui bouge (assemblée, travaux) n'y figure pas : affiches ponctuelles et lettre de la copropriété.

Deux formats, même contenu, même dessin (cadres arrondis, logo au centre de l'en-tête) :
    - A4 portrait ;
    - A3 paysage, proposé seulement s'il y a au moins un meublé de tourisme : deux colonnes,
      la semaine, les signalements et les meublés à gauche, les règles et le syndic à droite.

Les réglages du syndic sont dans data/<copro>/affiche.json. Rien de personnel sur l'affiche.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
COLLECTES = [("ordures", "Ordures ménagères"), ("tri", "Tri : emballages et papiers"), ("verre", "Verre")]
COURTS = {"ordures": "Ordures", "tri": "Tri", "verre": "Verre", "menage": "Ménage"}
MAX_TEXTE = 200
MAX_REGLES = 8
# Les thèmes du règlement en clair qui concernent la vie de tous les jours, dans l'ordre de l'affiche
THEMES_VIE = ("parties_communes", "nuisances", "animaux", "aspect", "securite", "stationnement")


class ReglagesInvalides(ValueError):
    pass


# --------------------------------------------------------------------------- #
# 1. Les réglages du syndic
# --------------------------------------------------------------------------- #
def _fichier(racine: Path, copro: str) -> Path:
    return Path(racine) / copro / "affiche.json"


def reglages(racine: Path, copro: str) -> dict:
    """{"collectes": {cle: [jours]}, "consigne_bacs", "encombrants", "menage": [jours],
    "regles": ["theme:rang"] ou None (choix par défaut)}."""
    f = _fichier(racine, copro)
    r = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    return {"collectes": {cle: r.get("collectes", {}).get(cle, []) for cle, _ in COLLECTES},
            "consigne_bacs": r.get("consigne_bacs", ""), "encombrants": r.get("encombrants", ""),
            "menage": r.get("menage", []), "regles": r.get("regles"), "renseigne": f.is_file()}


def enregistrer(racine: Path, copro: str, collectes: dict[str, list[str]], menage: list[str],
                consigne_bacs: str = "", encombrants: str = "", regles: list[str] | None = None) -> dict:
    for jours in [*collectes.values(), menage]:
        inconnus = [j for j in jours if j not in JOURS]
        if inconnus:
            raise ReglagesInvalides(f"Jour inconnu : {inconnus[0]}")
    textes = {"consigne_bacs": consigne_bacs, "encombrants": encombrants}
    for cle, t in textes.items():
        if len(t.strip()) > MAX_TEXTE:
            raise ReglagesInvalides(f"Texte trop long ({MAX_TEXTE} caractères au plus)")
    if regles is not None and len(regles) > MAX_REGLES:
        raise ReglagesInvalides(f"{MAX_REGLES} règles au plus : l'affiche doit rester lisible de loin")
    r = {"collectes": {cle: [j for j in JOURS if j in collectes.get(cle, [])] for cle, _ in COLLECTES},
         "menage": [j for j in JOURS if j in menage], **{k: v.strip() for k, v in textes.items()},
         "regles": regles}
    f = _fichier(racine, copro)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    return reglages(racine, copro)


def semaine(r: dict) -> list[list[str]]:
    """Pour chaque jour du lundi au dimanche, ce qui s'y passe : ["Ordures", "Ménage"…]."""
    jours = []
    for j in JOURS:
        jours.append([COURTS[cle] for cle, _ in COLLECTES if j in r["collectes"].get(cle, [])]
                     + (["Ménage"] if j in r["menage"] else []))
    return jours


def regles_disponibles(reglement: dict | None) -> list[dict]:
    """Les règles de la version en clair validée, thèmes de la vie quotidienne d'abord :
    [{"cle": "theme:rang", "theme", "regle", "articles"}]."""
    if not reglement or not reglement.get("valide_le"):
        return []
    ordre = list(THEMES_VIE) + [t for t in reglement["themes"] if t not in THEMES_VIE]
    return [{"cle": f"{t}:{i}", "theme": t, "regle": x["regle"], "articles": x.get("articles", [])}
            for t in ordre for i, x in enumerate(reglement["themes"].get(t, []))]


def regles_choisies(reglement: dict | None, r: dict) -> list[dict]:
    """Celles que le syndic a cochées ; par défaut, celles de la vie quotidienne (bacs, bruit, hall…)."""
    dispo = regles_disponibles(reglement)
    if r.get("regles") is not None:
        return [x for x in dispo if x["cle"] in r["regles"]][:MAX_REGLES]
    defaut = [x for x in dispo if x["theme"] in ("parties_communes", "nuisances", "animaux")]
    defaut += [x for x in dispo if x["theme"] in ("aspect", "securite") and
               any(m in x["regle"].lower() for m in ("linge", "poubelle"))]
    return defaut[:MAX_REGLES]


# --------------------------------------------------------------------------- #
# 2. Le dessin
# --------------------------------------------------------------------------- #
ENCRE, GRIS, FOND, ORANGE = (0.11, 0.1, 0.09), (0.34, 0.33, 0.31), (0.95, 0.95, 0.94), (0.76, 0.25, 0.05)


def syndic_de(fiche: dict) -> dict:
    sid = fiche["gouvernance"]["syndic"]["coproprietaire_id"]
    s = next(x for x in fiche["coproprietaires"] if x["id"] == sid)
    lot = next((l for l in fiche["lots"] if l["proprietaire"] == sid and l["type"] == "appartement"), None)
    return {"nom": s["nom"], "email": s.get("email"), "lot": lot["numero"] if lot else None}


class _Dessin:
    """Petits outils de dessin sur un canevas reportlab, en millimètres depuis le coin bas gauche."""

    def __init__(self, c, polices):
        from reportlab.lib.units import mm
        self.c, self.mm = c, mm
        self.n, self.g = polices

    def cadre(self, x, y, l, h, fond=None, trait=ENCRE, epaisseur=1.1):
        mm = self.mm
        self.c.setLineWidth(epaisseur)
        self.c.setStrokeColorRGB(*trait)
        if fond:
            self.c.setFillColorRGB(*fond)
        self.c.roundRect(x * mm, y * mm, l * mm, h * mm, 3.5 * mm, stroke=1, fill=1 if fond else 0)

    def texte(self, x, y, t, taille, gras=False, couleur=ENCRE, centre=False):
        self.c.setFillColorRGB(*couleur)
        self.c.setFont(self.g if gras else self.n, taille)
        (self.c.drawCentredString if centre else self.c.drawString)(x * self.mm, y * self.mm, t)

    def paragraphe(self, x, y, largeur, t, taille, gras=False, couleur=ENCRE, interligne=1.3) -> float:
        """Écrit t sur plusieurs lignes ; rend le y sous la dernière ligne."""
        from reportlab.lib.utils import simpleSplit
        pas = taille * interligne * 0.3528
        for ligne in simpleSplit(t, self.g if gras else self.n, taille, largeur * self.mm):
            self.texte(x, y, ligne, taille, gras, couleur)
            y -= pas
        return y

    def qr(self, x, y, cote, url):
        from reportlab.graphics import renderPDF
        from reportlab.graphics.barcode.qr import QrCodeWidget
        from reportlab.graphics.shapes import Drawing
        mm = self.mm
        w = QrCodeWidget(url)
        w.barLevel = "M"
        b = w.getBounds()
        d = Drawing(cote * mm, cote * mm, transform=[cote * mm / (b[2] - b[0]), 0, 0, cote * mm / (b[3] - b[1]), 0, 0])
        d.add(w)
        renderPDF.draw(d, self.c, x * mm, y * mm)


def _entete(D, nom, larg, haut, m, k):
    """« Votre copropriété » à gauche sur un filet, le logo au centre, un filet à droite."""
    from avis_appel import ICONE
    mm = D.mm
    cote = 20 * k
    yl = haut - m - 3 * k                       # ligne de base des filets
    D.c.setLineWidth(1.6)
    D.c.setStrokeColorRGB(*ENCRE)
    xg = larg / 2 - cote / 2 - 6 * k
    D.c.line(m * mm, yl * mm, xg * mm, yl * mm)
    D.c.line((larg / 2 + cote / 2 + 6 * k) * mm, yl * mm, (larg - m) * mm, yl * mm)
    D.texte(m + 2 * k, yl + 2.5 * k, nom, 17 * k, gras=True)
    D.c.drawImage(str(ICONE), (larg / 2 - cote / 2) * mm, (yl - cote / 2) * mm, cote * mm, cote * mm,
                  mask="auto", preserveAspectRatio=True)
    return yl - cote / 2 - 5 * k                # haut de la zone des cadres


def _semaine(D, x, y, l, h, r, k):
    """Le cadre « Chaque semaine » : sept cases, du lundi au dimanche."""
    D.cadre(x, y, l, h)
    D.texte(x + 7 * k, y + h - 11 * k, "Chaque semaine", 15 * k, gras=True)
    notes = [t for t in (r["consigne_bacs"], f"Encombrants : {r['encombrants']}" if r["encombrants"] else "") if t]
    bas_notes = 5 * k + 5.5 * k * len(notes)
    gouttiere = 3 * k
    lc = (l - 12 * k - 6 * gouttiere) / 7
    hc = h - 19 * k - bas_notes
    yc = y + bas_notes + 2 * k
    for i, (jour, quoi) in enumerate(zip(JOURS, semaine(r))):
        xc = x + 6 * k + i * (lc + gouttiere)
        D.cadre(xc, yc, lc, hc, fond=FOND if quoi else None, epaisseur=0.8)
        D.texte(xc + lc / 2, yc + hc - 7 * k, jour.capitalize(), 11.5 * k, gras=True, centre=True)
        for j, t in enumerate(quoi or ["—"]):
            D.texte(xc + lc / 2, yc + hc - 17 * k - j * 6.5 * k, t, 12 * k,
                    couleur=ENCRE if quoi else GRIS, centre=True)
    yn = y + bas_notes - 3 * k
    for t in notes:
        D.texte(x + 7 * k, yn, t[:110], 10.5 * k, couleur=GRIS)
        yn -= 5.5 * k


def _signalements(D, x, y, l, h, fiche, lien, anglais, k):
    from signalements import URGENCES, URGENCES_EN, astreintes
    D.cadre(x, y, l, h)
    yt = y + h - 11 * k
    D.texte(x + 7 * k, yt, "Un problème dans l’immeuble ?", 15 * k, gras=True)
    if anglais:
        yt -= 6 * k
        D.texte(x + 7 * k, yt, "A problem in the building?", 11 * k, gras=True, couleur=GRIS)
    etroit = l < 110                            # colonne d'A4 : le code au-dessus, le texte dessous
    if etroit:
        yy = D.paragraphe(x + 7 * k, yt - 9 * k, l - 14 * k,
                          "Panne, fuite, dégradation : scannez le code pour prévenir le syndic.", 11.5 * k)
        if anglais:
            yy = D.paragraphe(x + 7 * k, yy - 0.5 * k, l - 14 * k,
                              "Breakdown, leak, damage: scan the code to tell the building manager.", 9 * k, couleur=GRIS)
        cote = min(l * 0.5, 44)
        D.qr(x + (l - cote) / 2, yy - cote - 1 * k, cote, lien)
        xt, lt, yy = x + 7 * k, l - 14 * k, yy - cote - 7 * k
    else:
        cote = min(h - 26 * k, l * 0.42)
        D.qr(x + 5 * k, yt - 6 * k - cote, cote, lien)
        xt, lt = x + 9 * k + cote, l - cote - 16 * k
        yy = D.paragraphe(xt, yt - 10 * k, lt, "Panne, fuite, dégradation : scannez le code pour prévenir le syndic.",
                          11.5 * k)
        if anglais:
            yy = D.paragraphe(xt, yy - 0.5 * k, lt,
                              "Breakdown, leak, damage: scan the code to tell the building manager.", 9 * k, couleur=GRIS)
        yy -= 3 * k
    yy = D.paragraphe(xt, yy, lt, "Urgence : appelez d’abord" + (" / Emergency: call first" if anglais else ""),
                      9.5 * k, gras=True) - 1.5 * k
    for libelle, numero in URGENCES + astreintes(fiche):
        D.texte(xt, yy, numero, 11 * k, gras=True)
        yy = D.paragraphe(xt, yy - 4.5 * k, lt, URGENCES_EN.get(libelle, libelle) if anglais and libelle in URGENCES_EN
                          else libelle, 8.5 * k, couleur=GRIS) - 1.8 * k


def _meubles(D, x, y, l, h, n_meubles, k):
    D.cadre(x, y, l, h, fond=FOND)
    D.c.setFillColorRGB(*ORANGE)
    D.c.rect((x + 0.6) * D.mm, (y + 4 * k) * D.mm, 1.2 * k * D.mm, (h - 8 * k) * D.mm, stroke=0, fill=1)
    yy = D.paragraphe(x + 7 * k, y + h - 9 * k, l - 14 * k,
                      "Guests and residents alike: the building rules apply to everyone. Please keep it quiet, keep "
                      "the common areas clean and the entrance doors closed.", 11 * k, gras=True)
    yy = D.paragraphe(x + 7 * k, yy - 0.5 * k, l - 14 * k,
                      "Voyageurs comme résidents, le règlement s’applique à tous : tranquillité, propreté des parties "
                      "communes, sécurité des accès.", 9 * k, couleur=GRIS)
    D.texte(x + 7 * k, yy - 1.5 * k, f"{n_meubles} logement{'s' if n_meubles > 1 else ''} déclaré"
            f"{'s' if n_meubles > 1 else ''} en meublé de tourisme · propriétaires qui louent : informez le syndic.",
            8.5 * k, couleur=GRIS)


def _regles(D, x, y, l, h, regles, k):
    from reglement import THEMES
    D.cadre(x, y, l, h)
    D.texte(x + 7 * k, y + h - 11 * k, "Vivre ensemble", 15 * k, gras=True)
    yy = D.paragraphe(x + 7 * k, y + h - 18 * k, l - 14 * k,
                      "Les règles de l’immeuble, en clair. En cas de doute, c’est le règlement de copropriété qui fait foi.",
                      10 * k, couleur=GRIS) - 4 * k
    if not regles:
        D.paragraphe(x + 7 * k, yy, l - 14 * k, "Le syndic n’a pas encore validé la version en clair du règlement.",
                     10.5 * k, couleur=GRIS)
        return
    theme = None
    taille = 14 * k if len(regles) <= 6 else 12.5 * k
    for x_ in regles:
        if x_["theme"] != theme:
            theme = x_["theme"]
            yy -= 2 * k
            D.texte(x + 7 * k, yy, THEMES.get(theme, theme), 10.5 * k, gras=True, couleur=GRIS)
            yy -= 7 * k
        D.c.setFillColorRGB(*ENCRE)
        D.c.circle((x + 8.8 * k) * D.mm, (yy + 1.5 * k) * D.mm, 1.1 * k * D.mm, stroke=0, fill=1)
        art = f" (art. {', '.join(x_['articles'])})" if x_["articles"] else ""
        yy = D.paragraphe(x + 13 * k, yy, l - 20 * k, x_["regle"] + art, taille) - 3.2 * k
        if yy < y + 6 * k:
            break


def _syndic(D, x, y, l, h, s, k):
    D.cadre(x, y, l, h)
    D.texte(x + 7 * k, y + h - 10 * k, "Votre syndic", 13 * k, gras=True)
    detail = s["nom"] + (f" · boîte aux lettres du lot {s['lot']}" if s["lot"] else "") \
        + (f" · {s['email']}" if s["email"] else "")
    yy = D.paragraphe(x + 7 * k, y + h - 17 * k, l - 14 * k, detail, 11 * k)
    D.paragraphe(x + 7 * k, yy - 0.5 * k, l - 14 * k, "Tous les documents de la copropriété existent sur papier : "
                 "il suffit de le demander.", 8.5 * k, couleur=GRIS)


def generer(fiche: dict, r: dict, reglement: dict | None, lien_signalement: str, n_meubles: int, chemin: Path,
            format_papier: str = "A4") -> Path:
    """L'affiche permanente. A3 (paysage) seulement avec au moins un meublé de tourisme."""
    from reportlab.lib.pagesizes import A3, A4, landscape
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    from avis_appel import polices

    if format_papier == "A3" and n_meubles < 1:
        raise ReglagesInvalides("L'affiche A3 n'est proposée qu'avec au moins un meublé de tourisme déclaré")
    anglais = n_meubles > 0
    nom = fiche["copropriete"]["nom"]
    regles = regles_choisies(reglement, r)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    taille = landscape(A3) if format_papier == "A3" else A4
    c = canvas.Canvas(str(chemin), pagesize=taille)
    c.setTitle(f"{nom} – affiche du hall")
    D = _Dessin(c, polices(True))
    larg, haut = taille[0] / mm, taille[1] / mm
    m, g = (14, 10) if format_papier == "A3" else (11, 6)

    if format_papier == "A3":                   # le schéma : deux colonnes
        k = 1.0
        top = _entete(D, nom, larg, haut, m, k)
        lc = (larg - 2 * m - g) / 2
        xd = m + lc + g
        h_bas = 34
        h_sem = 78
        _semaine(D, m, top - h_sem, lc, h_sem, r, k)
        _meubles(D, m, m, lc, h_bas, n_meubles, k)
        _signalements(D, m, m + h_bas + g, lc, top - h_sem - g - (m + h_bas + g), fiche, lien_signalement, anglais, k)
        _syndic(D, xd, m, lc, h_bas, syndic_de(fiche), k)
        _regles(D, xd, m + h_bas + g, lc, top - (m + h_bas + g), regles, k)
    else:                                       # A4 : la semaine en haut, puis deux colonnes
        k = 0.72
        top = _entete(D, nom, larg, haut, m, k)
        h_sem = 56
        _semaine(D, m, top - h_sem, larg - 2 * m, h_sem, r, k)
        h_bas = 24
        y0 = m + h_bas + g
        if anglais:
            _meubles(D, m, y0, larg - 2 * m, 26, n_meubles, k)
            y0 += 26 + g
        lc = (larg - 2 * m - g) / 2
        hm = top - h_sem - g - y0
        _signalements(D, m, y0, lc, hm, fiche, lien_signalement, anglais, k)
        _regles(D, m + lc + g, y0, lc, hm, regles, k)
        _syndic(D, m, m, larg - 2 * m, h_bas, syndic_de(fiche), k)
    D.texte(larg / 2, 5, "Affiche sans information personnelle, préparée avec Mitoyen.", 6.5, couleur=GRIS, centre=True)
    c.showPage()
    c.save()
    return chemin


# --------------------------------------------------------------------------- #
# 3. Les affiches ponctuelles de l'assemblée générale (A4, même dessin)
# --------------------------------------------------------------------------- #
MOIS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
           "novembre", "décembre"]
JOURS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MAX_POINTS = 9


def _date_longue(d: date) -> str:
    return f"{JOURS_FR[d.weekday()]} {d.day}{'er' if d.day == 1 else ''} {MOIS_FR[d.month - 1]} {d.year}"


def _page_a4(chemin: Path, titre: str):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    from avis_appel import polices
    chemin.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(chemin), pagesize=A4)
    c.setTitle(titre)
    return c, _Dessin(c, polices(True)), A4[0] / mm, A4[1] / mm


def _liste(D, x, y, l, lignes, taille, k, bas):
    """Une puce par ligne ; s'arrête avant de déborder du cadre. Rend le y atteint."""
    for t in lignes:
        if y < bas:
            break
        D.c.setFillColorRGB(*ENCRE)
        D.c.circle((x + 1.5 * k) * D.mm, (y + 1.4 * k) * D.mm, 1.0 * k * D.mm, stroke=0, fill=1)
        y = D.paragraphe(x + 6 * k, y, l - 6 * k, t, taille) - 2.8 * k
    return y


def generer_avis_ag(fiche: dict, ag: dict, limite_vote: date, chemin: Path) -> Path:
    """« Avis d'assemblée générale » : à afficher quelques semaines avant, à retirer après."""
    nom = fiche["copropriete"]["nom"]
    c, D, larg, haut = _page_a4(chemin, f"{nom} – avis d'assemblée générale")
    k, m, g = 0.72, 11, 6
    top = _entete(D, nom, larg, haut, m, k)
    d = date.fromisoformat(ag["date"])
    l = larg - 2 * m

    # La date, en grand
    h1 = 52
    y1 = top - h1
    D.cadre(m, y1, l, h1, fond=FOND)
    D.texte(m + 7, y1 + h1 - 11, ag["titre"], 15, gras=True)
    D.texte(m + 7, y1 + h1 - 26, _date_longue(d).capitalize(), 26, gras=True)
    D.texte(m + 7, y1 + h1 - 36, f"à {ag['heure']}", 16, gras=True)
    D.paragraphe(m + 7, y1 + 8, l - 14, ag["lieu"] + (" · aussi en visioconférence" if ag.get("visio") else ""), 13)

    # Le programme
    bas = m + 24 + g + 44 + g
    y2 = y1 - g
    D.cadre(m, bas, l, y2 - bas)
    D.texte(m + 7, y2 - 11, "Au programme", 15, gras=True)
    points = [r["titre"] + (" (information)" if r["majorite"] == "info" else "") for r in ag["resolutions"]]
    if len(points) > MAX_POINTS:
        reste = len(points) - MAX_POINTS + 1
        points = points[:MAX_POINTS - 1] + [f"et {reste} autres points : voir la convocation"]
    _liste(D, m + 7, y2 - 21, l - 14, points, 12.5, 1, bas + 6)

    # Voter sans venir
    y3 = m + 24 + g
    D.cadre(m, y3, l, 44)
    D.texte(m + 7, y3 + 44 - 11, "Vous ne pouvez pas venir ?", 15, gras=True)
    yy = D.paragraphe(m + 7, y3 + 44 - 20, l - 14,
                      "Votez par correspondance avec le formulaire joint à votre convocation : il doit parvenir au "
                      f"syndic au plus tard le {limite_vote:%d/%m/%Y}.", 12)
    D.paragraphe(m + 7, yy - 1, l - 14, "Vous pouvez aussi donner pouvoir à la personne de votre choix pour vous "
                 "représenter.", 12)

    _syndic(D, m, m, l, 24, syndic_de(fiche), k)
    D.texte(larg / 2, 5, "À retirer après l'assemblée. Préparée avec Mitoyen.", 6.5, couleur=GRIS, centre=True)
    c.showPage()
    c.save()
    return chemin


def generer_decisions_ag(fiche: dict, ag: dict, resultats: list[dict], chemin: Path) -> Path:
    """« Ce qu'a décidé l'assemblée » : adopté ou rejeté, jamais qui a voté quoi. À afficher un mois environ."""
    nom = fiche["copropriete"]["nom"]
    c, D, larg, haut = _page_a4(chemin, f"{nom} – décisions de l'assemblée générale")
    k, m, g = 0.72, 11, 6
    top = _entete(D, nom, larg, haut, m, k)
    d = date.fromisoformat(ag["date"])
    l = larg - 2 * m
    votes = [r for r in resultats if not r.get("information")]

    h1 = 30
    y1 = top - h1
    D.cadre(m, y1, l, h1, fond=FOND)
    D.texte(m + 7, y1 + h1 - 12, "Ce qu’a décidé l’assemblée", 20, gras=True)
    D.texte(m + 7, y1 + 8, f"{ag['titre']} du {_date_longue(d)}", 13)

    bas = m + 24 + g + 34 + g
    y2 = y1 - g
    D.cadre(m, bas, l, y2 - bas)
    y = y2 - 13
    lc = l - 14 - 30
    for r in votes:
        if y < bas + 8:
            D.texte(m + 7, y, "et d’autres décisions : voir le procès-verbal", 11, couleur=GRIS)
            break
        verdict = "Adopté" if r["adoptee"] else "Rejeté"
        D.texte(m + 7 + lc + 4, y, verdict, 12.5, gras=True, couleur=ENCRE if r["adoptee"] else GRIS)
        y = D.paragraphe(m + 7, y, lc, f"{r['num']}. {r['titre']}", 12.5) - 1.5
        D.c.setStrokeColorRGB(0.85, 0.85, 0.83)
        D.c.setLineWidth(0.5)
        D.c.line((m + 7) * D.mm, (y + 1.5) * D.mm, (m + l - 7) * D.mm, (y + 1.5) * D.mm)
        y -= 5
    if not votes:
        D.texte(m + 7, y, "Aucune résolution soumise au vote.", 12.5, couleur=GRIS)

    y3 = m + 24 + g
    D.cadre(m, y3, l, 34)
    D.texte(m + 7, y3 + 34 - 11, "Et maintenant ?", 15, gras=True)
    D.paragraphe(m + 7, y3 + 34 - 20, l - 14,
                 "Le procès-verbal complet est envoyé dans le mois aux copropriétaires absents ou opposants ; "
                 "chacun peut le demander au syndic. Ceux qui ont voté contre ou n’étaient pas représentés "
                 "disposent de deux mois après sa notification pour contester une décision.", 11)

    _syndic(D, m, m, l, 24, syndic_de(fiche), k)
    D.texte(larg / 2, 5, "Sans vote nominatif. À afficher environ un mois. Préparée avec Mitoyen.", 6.5,
            couleur=GRIS, centre=True)
    c.showPage()
    c.save()
    return chemin
