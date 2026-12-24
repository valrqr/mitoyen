"""
alerte.py — Prévenir l'administrateur par e-mail à chaque erreur du serveur.

Une erreur non prévue (500) envoie un e-mail à ALERTE_ADRESSE par le SMTP de core/courriel.py.
Rien n'est envoyé si ALERTE_ADRESSE ou le SMTP n'est pas réglé : l'erreur reste dans le journal
du service (journalctl -u mitoyen).

Ce que contient le message, et ce qu'il ne contient jamais :
    - oui : l'heure, l'instance, la méthode, le modèle de la route (« /app/{copro}/travaux »),
      le type de l'exception, la pile réduite aux fichiers, lignes et fonctions ;
    - non : le texte de l'exception, les valeurs des variables, l'adresse réelle demandée,
      les paramètres, les cookies, le corps de la requête. Ces éléments peuvent contenir le nom
      d'une copropriété ou d'un copropriétaire ; ils restent dans le journal du serveur.

Pour ne pas inonder la boîte :
    - une même erreur (même type, même endroit) part au plus une fois par heure ;
    - au plus 10 e-mails par heure en tout ;
    - les erreurs retenues sont comptées et signalées dans l'e-mail suivant.

L'envoi se fait dans un fil séparé : la réponse à l'utilisateur n'attend pas le SMTP.
"""

from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
import traceback
from datetime import datetime
from zoneinfo import ZoneInfo

try:
    import courriel
except ImportError:  # importé comme paquet
    from core import courriel

journal = logging.getLogger("mitoyen.alerte")

DELAI_MEME_ERREUR = 3600      # secondes entre deux e-mails pour la même erreur
MAX_PAR_HEURE = 10            # e-mails au plus par heure glissante

_verrou = threading.Lock()
_dernier_envoi: dict[str, float] = {}
_envois: list[float] = []
_retenues = 0


def active() -> bool:
    return bool(os.getenv("ALERTE_ADRESSE")) and courriel.configure()


def reinitialiser() -> None:
    """Pour les tests."""
    global _retenues
    with _verrou:
        _dernier_envoi.clear()
        _envois.clear()
        _retenues = 0


def _pile(exc: BaseException) -> list[str]:
    """Fichiers, lignes et fonctions seulement : ni valeurs, ni texte de l'exception."""
    lignes = []
    for f in traceback.extract_tb(exc.__traceback__):
        chemin = f.filename
        for repere in ("/core/", "/moteur/", "/scripts/", "/site-packages/"):
            if repere in chemin:
                chemin = chemin[chemin.index(repere) + 1:]
                break
        else:
            chemin = os.path.basename(chemin)
        lignes.append(f"{chemin}:{f.lineno} dans {f.name}")
    return lignes


def signature(exc: BaseException) -> str:
    pile = _pile(exc)
    endroit = pile[-1] if pile else ""
    return hashlib.sha256(f"{type(exc).__name__}|{endroit}".encode()).hexdigest()[:12]


def message(exc: BaseException, methode: str, route: str, quand: datetime | None = None) -> tuple[str, str]:
    quand = quand or datetime.now(ZoneInfo("Europe/Paris"))
    instance = os.getenv("MITOYEN_INSTANCE", "mitoyen")
    nom = type(exc).__name__
    objet = f"[{instance}] Erreur serveur : {nom} sur {methode} {route}"
    pile = _pile(exc)
    texte = "\n".join([
        f"Instance : {instance}",
        f"Heure : {quand.strftime('%d/%m/%Y %H:%M:%S')} (heure de Paris)",
        f"Requête : {methode} {route}",
        f"Erreur : {nom}",
        f"Signature : {signature(exc)}",
        "",
        "Pile (fichiers et lignes) :",
        *[f"  {l}" for l in pile[-12:]],
        "",
        "Le détail complet est dans le journal du serveur : journalctl -u mitoyen --since \"-1h\"",
        "Ce message ne contient volontairement aucune donnée de copropriété.",
    ])
    return objet, texte


def _autoriser(sig: str, maintenant: float) -> tuple[bool, int]:
    """Décide si l'e-mail part. Renvoie (part, nombre d'erreurs retenues à signaler)."""
    global _retenues
    with _verrou:
        _envois[:] = [t for t in _envois if maintenant - t < 3600]
        trop_tot = maintenant - _dernier_envoi.get(sig, -1e12) < DELAI_MEME_ERREUR
        if trop_tot or len(_envois) >= MAX_PAR_HEURE:
            _retenues += 1
            return False, 0
        _dernier_envoi[sig] = maintenant
        _envois.append(maintenant)
        retenues, _retenues = _retenues, 0
        return True, retenues


def signaler(exc: BaseException, methode: str, route: str, *, attendre: bool = False,
             maintenant: float | None = None) -> bool:
    """Envoie l'alerte si c'est permis. Renvoie True si un e-mail est parti (ou est en cours)."""
    if not active():
        return False
    part, retenues = _autoriser(signature(exc), time.time() if maintenant is None else maintenant)
    if not part:
        return False
    objet, texte = message(exc, methode, route)
    if retenues:
        texte += f"\n\n{retenues} autre(s) erreur(s) retenue(s) depuis le dernier e-mail (limite d'envoi)."

    def envoi():
        try:
            courriel.envoyer(os.environ["ALERTE_ADRESSE"], objet, texte)
        except courriel.CourrielIndisponible as e:
            journal.warning("Alerte e-mail non envoyée : %s", e)

    if attendre:
        envoi()
    else:
        threading.Thread(target=envoi, daemon=True).start()
    return True


def modele_de_route(scope: dict) -> str:
    """Le modèle de la route (« /app/{copro}/travaux »), jamais l'adresse réelle demandée."""
    route = scope.get("route")
    chemin = getattr(route, "path", None)
    if chemin:
        return chemin
    return "(route inconnue)"
