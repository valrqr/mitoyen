"""
page_signalement.py — La page que les copropriétaires ouvrent depuis le QR code du hall.

Même esprit que la page de vote : HTML servi par le moteur, aucun JavaScript, lisible sur téléphone,
accessible au clavier. Les urgences passent avant le formulaire ; la liste visible de tous ne montre
ni description, ni photo, ni contact.
"""

from __future__ import annotations

from datetime import datetime
from html import escape

from .page_vote import ICONE_URI, STYLE

STYLE_SIGNALEMENT = """
.urgence{background:#fff;border:2px solid #1E1E1E;border-radius:12px;padding:12px 16px;margin:0 0 20px}
.urgence h2{font-size:17px;margin:0 0 6px}.urgence ul{margin:0;padding-left:18px}.urgence li{margin:4px 0}
.urgence a{font-weight:700}
.absence{background:#F1F2EF;border-radius:12px;padding:12px 16px;margin:0 0 20px}
label.champ{display:block;font-weight:700;margin:0 0 6px}
.aide{font-size:14px;color:#4A4945;margin:-2px 0 8px}
input[type=text],textarea,input[type=file]{width:100%;font:inherit;padding:12px;border:2px solid #E3E1DA;border-radius:10px;
background:#fff;margin:0 0 16px}textarea{min-height:110px}
input[type=text]:focus,textarea:focus{outline:3px solid #C2410C;outline-offset:1px}
.niveaux{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.piege{position:absolute;left:-9999px}
h2.suivi{font-size:19px;margin:28px 0 10px}
.ligne{background:#fff;border:1px solid #E3E1DA;border-radius:12px;padding:12px 14px;margin:0 0 8px}
.ligne .etat{display:inline-block;font-size:13px;font-weight:700;border:1.5px solid #1E1E1E;border-radius:999px;padding:1px 9px}
.ligne .etat.regle{background:#1E1E1E;color:#fff}
.ligne .quand{font-size:13px;color:#5F5E5A}
.langue{text-align:right;margin:0 0 4px}.langue a{font-weight:700}
"""


# Les textes de la page, en français et en anglais (immeuble avec au moins un meublé de tourisme :
# les voyageurs scannent aussi le QR code du hall).
TEXTES = {
    "fr": {"titre": "Signaler un problème", "sous": "Votre message arrive directement au syndic.",
           "urgence": "Danger immédiat ? Appelez d’abord", "quoi": "De quoi s’agit-il ?", "ou": "Où ?",
           "aide_ou": "Bâtiment, étage, cave, local poubelles, porte du parking…",
           "constat": "Qu’avez-vous constaté ?",
           "aide_constat": "Décrivez ce qui est abîmé ou en panne. Ne nommez personne : un signalement décrit des faits.",
           "urgent": "Est-ce urgent ?", "photo": "Une photo (facultatif)",
           "aide_photo": "Photographiez le problème, pas les personnes. La position GPS de la photo est effacée.",
           "contact": "Pour vous recontacter (facultatif)",
           "aide_contact": "Votre nom ou votre appartement. Seul le syndic le voit.", "envoyer": "Envoyer au syndic",
           "deja": "Déjà signalé", "aide_deja": "Si votre problème y figure déjà, inutile de le signaler à nouveau.",
           "aucun": "Aucun signalement en cours.", "signale_le": "Signalé le",
           "pied": "Ce lien est réservé aux habitants de l’immeuble : ne le diffusez pas en dehors. "
                   "Page préparée par Mitoyen pour le syndic de votre copropriété.",
           "autre_langue": ("en", "English")},
    "en": {"titre": "Report a problem", "sous": "Your message goes straight to the building manager (syndic).",
           "urgence": "Immediate danger? Call first", "quoi": "What is it about?", "ou": "Where?",
           "aide_ou": "Building, floor, cellar, bin room, car park door…",
           "constat": "What did you notice?",
           "aide_constat": "Describe what is damaged or not working. Do not name anyone: a report describes facts.",
           "urgent": "Is it urgent?", "photo": "A photo (optional)",
           "aide_photo": "Photograph the problem, not people. The photo’s GPS location is removed.",
           "contact": "How to reach you (optional)",
           "aide_contact": "Your name or flat number. Only the building manager sees it.",
           "envoyer": "Send to the building manager", "deja": "Already reported",
           "aide_deja": "If your problem is already listed, there is no need to report it again.",
           "aucun": "No open reports.", "signale_le": "Reported on",
           "pied": "This link is for the building’s occupants and guests only: please do not share it. "
                   "Page prepared by Mitoyen for the building manager.",
           "autre_langue": ("fr", "Français")},
}
CATEGORIES_EN = {"fuite": "Leak or water damage", "electricite": "Lighting or electricity in common areas",
                 "acces": "Door, lock, intercom, key fob", "ascenseur": "Lift", "proprete": "Cleanliness, bulky waste, bins",
                 "degradation": "Damage or vandalism", "nuisibles": "Pests (insects, rodents)", "autre": "Other"}
NIVEAUX_EN = {"genant": "Annoying", "urgent": "Urgent"}
STATUTS_EN = {"Reçu": "Received", "En cours": "In progress", "Réglé": "Fixed", "Sans suite": "Closed"}
URGENCES_EN = {"Pompiers, urgence vitale": "Fire brigade, life-threatening emergency",
               "Odeur ou fuite de gaz (GRDF, gratuit, 24 h/24)": "Gas smell or leak (free, 24/7)"}


def _page(titre: str, copropriete: str, corps: str, langue: str = "fr") -> str:
    t = TEXTES[langue]
    return (f'<!doctype html><html lang="{langue}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<meta name="robots" content="noindex, nofollow"><title>{escape(titre)} – Mitoyen</title>'
            + (f'<link rel="icon" type="image/png" href="{ICONE_URI}">' if ICONE_URI else "") +
            f'<style>{STYLE}{STYLE_SIGNALEMENT}</style></head><body><main>'
            f'<header>' + (f'<img src="{ICONE_URI}" alt="" width="34" height="32">' if ICONE_URI else "")
            + f'<span class="marque">Mitoyen</span></header>{corps}'
            f'<footer>{escape(copropriete)}{". " if copropriete else ""}{t["pied"]}</footer></main></body></html>')


def _quand(iso: str) -> str:
    d = datetime.fromisoformat(iso)
    return f"{d:%d/%m/%Y}"


def page_signaler(copropriete: str, categories: dict, niveaux: dict, urgences: list[tuple[str, str]],
                  suivi: list[dict], message: str | None = None, erreur: str | None = None,
                  saisie: dict | None = None, absence: dict | None = None, langue: str = "fr",
                  bilingue: bool = False) -> str:
    """bilingue : l'immeuble compte un meublé de tourisme ; un lien permet de passer au français ou à l'anglais."""
    saisie = saisie or {}
    langue = langue if langue in TEXTES else "fr"
    t = TEXTES[langue]
    en = langue == "en"
    if absence and absence.get("contact"):
        urgences = urgences + [(absence["contact"]["libelle"], absence["contact"]["telephone"])]
    h = []
    if bilingue:
        code, libelle = t["autre_langue"]
        h.append(f'<p class="langue"><a href="?lang={code}" hreflang="{code}" lang="{code}">{libelle}</a></p>')
    h += [f'<h1>{t["titre"]}</h1>', f'<p class="sous">{escape(copropriete)}. {t["sous"]}</p>']
    if message:
        h.append(f'<p class="ok" role="status">{escape(message)}</p>')
    if erreur:
        h.append(f'<p class="erreur" role="alert">{escape(erreur)}</p>')
    if absence:
        h.append(f'<p class="absence">{escape(absence["texte"])}</p>')

    tel = "".join(f'<li><a href="tel:{escape(n.replace(" ", ""))}">{escape(n)}</a> : '
                  f'{escape(URGENCES_EN.get(l, l) if en else l)}</li>' for l, n in urgences)
    h.append(f'<section class="urgence" aria-labelledby="t-urgence"><h2 id="t-urgence">{t["urgence"]}</h2>'
             f'<ul>{tel}</ul></section>')

    cats = "".join(
        f'<label class="option"><input type="radio" name="categorie" value="{escape(k)}" required'
        f'{" checked" if saisie.get("categorie") == k else ""}><span class="titre">'
        f'{escape(CATEGORIES_EN.get(k, v["libelle"]) if en else v["libelle"])}</span></label>'
        for k, v in categories.items())
    nivs = "".join(
        f'<label class="option"><input type="radio" name="niveau" value="{escape(k)}" required'
        f'{" checked" if saisie.get("niveau", "genant") == k else ""}><span class="titre">'
        f'{escape(NIVEAUX_EN.get(k, v) if en else v)}</span></label>'
        for k, v in niveaux.items())
    h.append(
        '<form method="post" enctype="multipart/form-data">'
        f'<input type="hidden" name="langue" value="{langue}">'
        f'<fieldset><legend>{t["quoi"]}</legend>{cats}</fieldset>'
        f'<label class="champ" for="lieu">{t["ou"]}</label>'
        f'<p class="aide" id="aide-lieu">{t["aide_ou"]}</p>'
        f'<input type="text" id="lieu" name="lieu" required maxlength="120" aria-describedby="aide-lieu" value="{escape(saisie.get("lieu", ""))}">'
        f'<label class="champ" for="description">{t["constat"]}</label>'
        f'<p class="aide" id="aide-desc">{t["aide_constat"]}</p>'
        f'<textarea id="description" name="description" required maxlength="2000" aria-describedby="aide-desc">{escape(saisie.get("description", ""))}</textarea>'
        f'<fieldset><legend>{t["urgent"]}</legend><div class="niveaux">{nivs}</div></fieldset>'
        f'<label class="champ" for="photo">{t["photo"]}</label>'
        f'<p class="aide" id="aide-photo">{t["aide_photo"]}</p>'
        '<input type="file" id="photo" name="photo" accept="image/*" aria-describedby="aide-photo">'
        f'<label class="champ" for="contact">{t["contact"]}</label>'
        f'<p class="aide" id="aide-contact">{t["aide_contact"]}</p>'
        f'<input type="text" id="contact" name="contact" maxlength="120" aria-describedby="aide-contact" value="{escape(saisie.get("contact", ""))}">'
        '<label class="piege" aria-hidden="true">Ne pas remplir<input type="text" name="site_web" tabindex="-1" autocomplete="off"></label>'
        f'<button type="submit">{t["envoyer"]}</button></form>')

    h.append(f'<h2 class="suivi">{t["deja"]}</h2>')
    if suivi:
        h.append(f'<p class="aide">{t["aide_deja"]}</p>')
        for s in suivi:
            cls = "etat regle" if s["statut"] == "regle" else "etat"
            note = f'<br><span class="detail">{escape(s["note"])}</span>' if s.get("note") else ""
            statut = STATUTS_EN.get(s["statut_libelle"], s["statut_libelle"]) if en else s["statut_libelle"]
            categorie = next((CATEGORIES_EN[k] for k, v in categories.items() if v["libelle"] == s["categorie"]
                              and k in CATEGORIES_EN), s["categorie"]) if en else s["categorie"]
            h.append(f'<div class="ligne"><span class="{cls}">{escape(statut)}</span> '
                     f'<strong>{escape(categorie)}</strong>, {escape(s["lieu"])}<br>'
                     f'<span class="quand">{t["signale_le"]} {_quand(s["cree_le"])}</span>{note}</div>')
    else:
        h.append(f'<p class="aide">{t["aucun"]}</p>')
    return _page(t["titre"], copropriete, "".join(h), langue)


def page_lien_invalide() -> str:
    return _page("Lien invalide", "",
                 '<h1>Lien invalide</h1><p class="erreur">Ce lien n’est plus valable. Le syndic l’a peut-être renouvelé : '
                 'utilisez le QR code affiché dans le hall, ou déposez un mot dans sa boîte aux lettres.</p>')
