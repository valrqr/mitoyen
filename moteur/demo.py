"""
demo.py — Le mode démonstration de Mitoyen (demo.mitoyen.app).

Une instance de démonstration tourne avec des données fictives remises à zéro chaque nuit.
Trois réglages (fichier .env du service) :

    MITOYEN_DEMO=1              active le mode démonstration
    MITOYEN_DEMO_OUVERTE=1      accès en un clic, sans mot de passe (ouverture publique) ;
                                absent ou 0 : il faut le mot de passe de l'interface (essais privés)
    MITOYEN_DEMO_AU=2027-05-20  la date du jour de la démonstration (par défaut le 20 mai 2027)

En mode démonstration :
    - un bandeau le rappelle sur chaque page ;
    - le dépôt de fichiers est désactivé (aucun fichier d'un inconnu n'est hébergé) ;
    - la création de liens publics est désactivée (la démo ne sert pas à publier des pages) ;
    - chaque adresse IP est limitée à MAX_ENVOIS formulaires par FENETRE secondes.

Rien ne part par e-mail depuis l'application : les envois passent par n8n, absent de la démo.
"""

from __future__ import annotations

import os
import time
from collections import defaultdict, deque
from datetime import date
from html import escape

from starlette.requests import Request
from starlette.responses import HTMLResponse

AU_PAR_DEFAUT = date(2027, 5, 20)
COPRO = "mimosas"         # la copropriété où l'on arrive en entrant dans la démo
MAX_ENVOIS = 60          # formulaires envoyés…
FENETRE = 10 * 60        # … par tranche de 10 minutes et par adresse IP

# Chemins dont la fin crée un lien public (partage du règlement, du bulletin, des pièces, etc.)
FINS_LIEN_PUBLIC = ("/partage", "/lien")
SEGMENT_LIEN_PUBLIC = "/lien/"

_envois: dict[str, deque] = defaultdict(deque)


def actif() -> bool:
    return os.getenv("MITOYEN_DEMO", "") == "1"


def ouverte() -> bool:
    return actif() and os.getenv("MITOYEN_DEMO_OUVERTE", "") == "1"


def jour() -> date:
    """La date du jour de la démonstration."""
    try:
        return date.fromisoformat(os.getenv("MITOYEN_DEMO_AU", ""))
    except ValueError:
        return AU_PAR_DEFAUT


def motif_blocage(methode: str, chemin: str, type_contenu: str) -> str | None:
    """Pourquoi cette requête est refusée en démonstration, ou None si elle passe."""
    if methode in ("GET", "HEAD", "OPTIONS"):
        return None
    if type_contenu.startswith("multipart/form-data"):
        return ("Le dépôt de fichiers est désactivé dans la démo : aucun fichier envoyé par un visiteur "
                "n'est conservé. Dans votre copropriété, vous joindrez ici vos relevés, devis et pièces.")
    if chemin.endswith(FINS_LIEN_PUBLIC) or SEGMENT_LIEN_PUBLIC in chemin:
        return ("La création de liens publics est désactivée dans la démo. Dans votre copropriété, ce lien "
                "permet de partager la page avec les copropriétaires, sans compte.")
    return None


def trop_d_envois(ip: str, maintenant: float | None = None) -> bool:
    """Vrai si cette adresse a dépassé la limite de formulaires ; sinon, compte l'envoi."""
    t = time.monotonic() if maintenant is None else maintenant
    file = _envois[ip]
    while file and t - file[0] > FENETRE:
        file.popleft()
    if len(file) >= MAX_ENVOIS:
        return True
    file.append(t)
    return False


def _page_refus(message: str, statut: int) -> HTMLResponse:
    return HTMLResponse(f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Démonstration – Mitoyen</title><link rel="icon" href="/statique/icone_64.png">
<link rel="stylesheet" href="/statique/app.css"></head>
<body><div class="connexion"><div class="formulaire">
<a class="marque" href="/app"><img src="/statique/icone_64.png" alt="">Mitoyen</a>
<p class="bandeau-demo" role="status">{escape(message)}</p>
<a class="bouton" href="javascript:history.back()">Revenir à la page précédente</a>
</div></div></body></html>""", status_code=statut)


async def garde(request: Request, call_next):
    """Intergiciel : n'agit qu'en mode démonstration."""
    if not actif():
        return await call_next(request)
    motif = motif_blocage(request.method, request.url.path, request.headers.get("content-type", ""))
    if motif:
        return _page_refus(motif, 403)
    if request.method == "POST":
        ip = request.client.host if request.client else "?"
        if trop_d_envois(ip):
            return _page_refus("Beaucoup de formulaires envoyés en peu de temps : la démo fait une pause "
                               "de quelques minutes pour cette connexion. Réessayez un peu plus tard.", 429)
    return await call_next(request)
