"""
acces.py — Se connecter avec un code reçu par e-mail (offre hébergée).

Chaque personne a un compte, identifié par son adresse e-mail, et un rôle par copropriété :
syndic, suppléant ou conseil syndical. Pour se connecter, elle saisit son adresse ; Mitoyen lui
envoie un code à 6 chiffres :
    - valable 10 minutes, à usage unique ;
    - conservé seulement sous forme hachée (HMAC-SHA256 avec le secret de session) ;
    - 5 essais au plus, puis il faut en demander un autre ;
    - 3 codes au plus par quart d'heure pour une même adresse.

La réponse à une demande de code est la même que l'adresse ait un compte ou non : on ne révèle
pas qui utilise Mitoyen.

L'auto-hébergement garde le mot de passe unique : ce module ne sert que si MITOYEN_ACCES=code.

Une fois le code accepté, l'appareil reste connecté 30 jours. Chaque appareil connecté est
enregistré côté serveur : la page « Mes appareils » les liste et permet d'en déconnecter un, ou
tous d'un coup (téléphone perdu, ordinateur prêté). Le cookie de session ne suffit donc pas :
un appareil retiré de la liste est déconnecté à sa requête suivante. On ne garde ni l'adresse IP
ni le navigateur complet, seulement un libellé (« Firefox sur Mac »).

Pour les actions sensibles (export complet des données, dossier de transfert), le code est
redemandé s'il date de plus de 15 minutes.

Fichiers, dans le dossier des données (droits 600) :
    _acces/comptes.json    {adresse: {"nom": str | None, "copros": {copro: rôle}}}
    _acces/codes.json      {adresse: {"hache", "expire", "essais", "demandes": [horodatages]}}
    _acces/appareils.json  {adresse: {empreinte: {"libelle", "cree", "vu", "expire"}}}
                           (l'empreinte est le SHA-256 de l'identifiant du cookie, jamais l'identifiant)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

DUREE_CODE = timedelta(minutes=10)
ESSAIS_MAX = 5
CODES_PAR_FENETRE = 3
FENETRE = timedelta(minutes=15)
DUREE_APPAREIL = timedelta(days=30)
RAFRAICHIR_VU = timedelta(hours=1)
CONFIRMATION_VALABLE = timedelta(minutes=15)
ROLES = {"syndic": "Syndic", "suppleant": "Suppléant", "conseil": "Conseil syndical"}
ADRESSE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AccesInvalide(ValueError):
    pass


def normaliser(adresse: str) -> str:
    a = (adresse or "").strip().lower()
    if len(a) > 254 or not ADRESSE.match(a):
        raise AccesInvalide("Adresse e-mail invalide.")
    return a


def _dossier(racine: Path) -> Path:
    d = Path(racine) / "_acces"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _lire(racine: Path, nom: str) -> dict:
    f = _dossier(racine) / nom
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}


def _ecrire(racine: Path, nom: str, contenu: dict) -> None:
    """Écriture atomique, lisible par le seul service."""
    d = _dossier(racine)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=f".{nom}.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(contenu, f, ensure_ascii=False, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, d / nom)


# --------------------------------------------------------------------------- #
# Comptes
# --------------------------------------------------------------------------- #
def comptes(racine: Path) -> dict:
    return _lire(racine, "comptes.json")


def compte(racine: Path, adresse: str) -> dict | None:
    try:
        return comptes(racine).get(normaliser(adresse))
    except AccesInvalide:
        return None


def donner_acces(racine: Path, adresse: str, copro: str, role: str, nom: str | None = None) -> dict:
    if role not in ROLES:
        raise AccesInvalide(f"Rôle inconnu : {role} (syndic, suppleant ou conseil).")
    a = normaliser(adresse)
    tous = comptes(racine)
    c = tous.setdefault(a, {"nom": None, "copros": {}})
    if nom:
        c["nom"] = nom.strip()[:120]
    c["copros"][copro] = role
    _ecrire(racine, "comptes.json", tous)
    return c


def retirer_acces(racine: Path, adresse: str, copro: str | None = None) -> None:
    """Retire une copropriété, ou tout le compte si copro est None."""
    a = normaliser(adresse)
    tous = comptes(racine)
    if a not in tous:
        return
    if copro is None:
        del tous[a]
    else:
        tous[a]["copros"].pop(copro, None)
        if not tous[a]["copros"]:
            del tous[a]
    _ecrire(racine, "comptes.json", tous)
    codes = _lire(racine, "codes.json")
    if a not in tous and codes.pop(a, None) is not None:
        _ecrire(racine, "codes.json", codes)
    if a not in tous:
        fermer_tous(racine, a)


def copros_de(racine: Path, adresse: str) -> dict[str, str]:
    c = compte(racine, adresse)
    return dict(c["copros"]) if c else {}


# --------------------------------------------------------------------------- #
# Codes
# --------------------------------------------------------------------------- #
def _hacher(secret: str, adresse: str, code: str) -> str:
    return hmac.new(secret.encode(), f"{adresse}:{code}".encode(), hashlib.sha256).hexdigest()


def demander_code(racine: Path, secret: str, adresse: str, maintenant: datetime | None = None) -> str | None:
    """Le code à envoyer, ou None si l'adresse n'a pas de compte ou a trop demandé.
    L'appelant répond de la même façon dans tous les cas."""
    maintenant = maintenant or datetime.now()
    a = normaliser(adresse)
    if a not in comptes(racine):
        return None
    codes = _lire(racine, "codes.json")
    e = codes.get(a, {})
    recentes = [t for t in e.get("demandes", []) if datetime.fromisoformat(t) > maintenant - FENETRE]
    if len(recentes) >= CODES_PAR_FENETRE:
        return None
    code = f"{secrets.randbelow(10**6):06d}"
    codes[a] = {"hache": _hacher(secret, a, code), "expire": (maintenant + DUREE_CODE).isoformat(),
                "essais": 0, "demandes": recentes + [maintenant.isoformat()]}
    _ecrire(racine, "codes.json", codes)
    return code


def verifier_code(racine: Path, secret: str, adresse: str, code: str,
                  maintenant: datetime | None = None) -> dict | None:
    """Le compte si le code est bon (il est alors consommé), sinon None."""
    maintenant = maintenant or datetime.now()
    try:
        a = normaliser(adresse)
    except AccesInvalide:
        return None
    code = re.sub(r"\s", "", code or "")
    codes = _lire(racine, "codes.json")
    e = codes.get(a)
    if not e or not e.get("hache") or datetime.fromisoformat(e["expire"]) < maintenant or e["essais"] >= ESSAIS_MAX:
        return None
    if not re.fullmatch(r"\d{6}", code) or not hmac.compare_digest(e["hache"], _hacher(secret, a, code)):
        e["essais"] += 1
        _ecrire(racine, "codes.json", codes)
        return None
    e["hache"] = None                      # usage unique
    _ecrire(racine, "codes.json", codes)
    return compte(racine, a)


# --------------------------------------------------------------------------- #
# Appareils connectés
# --------------------------------------------------------------------------- #
def _empreinte(ident: str) -> str:
    return hashlib.sha256(f"appareil:{ident}".encode()).hexdigest()[:32]


def libelle_appareil(user_agent: str | None) -> str:
    """« Firefox sur Mac » : assez pour se reconnaître, sans conserver le navigateur complet."""
    ua = user_agent or ""
    navigateur = next((n for cle, n in (("Edg/", "Edge"), ("Firefox/", "Firefox"), ("OPR/", "Opera"),
                                        ("Chrome/", "Chrome"), ("Safari/", "Safari")) if cle in ua), "Navigateur")
    systeme = next((s for cle, s in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"),
                                     ("Windows", "Windows"), ("Mac OS X", "Mac"), ("Macintosh", "Mac"),
                                     ("CrOS", "Chromebook"), ("Linux", "Linux")) if cle in ua), None)
    return f"{navigateur} sur {systeme}" if systeme else navigateur


def ouvrir_appareil(racine: Path, adresse: str, user_agent: str | None, maintenant: datetime | None = None) -> str:
    """Enregistre l'appareil qui vient de saisir un bon code. Renvoie l'identifiant à mettre dans
    la session (jamais conservé tel quel côté serveur)."""
    maintenant = maintenant or datetime.now()
    a = normaliser(adresse)
    ident = secrets.token_urlsafe(24)
    tous = _lire(racine, "appareils.json")
    liste = {k: v for k, v in tous.get(a, {}).items() if datetime.fromisoformat(v["expire"]) > maintenant}
    liste[_empreinte(ident)] = {"libelle": libelle_appareil(user_agent), "cree": maintenant.isoformat(timespec="seconds"),
                                "vu": maintenant.isoformat(timespec="seconds"),
                                "expire": (maintenant + DUREE_APPAREIL).isoformat(timespec="seconds")}
    tous[a] = liste
    _ecrire(racine, "appareils.json", tous)
    return ident


def appareil_valide(racine: Path, adresse: str | None, ident: str | None, maintenant: datetime | None = None) -> bool:
    """L'appareil est-il toujours connecté ? Met à jour « vu » au plus une fois par heure."""
    if not adresse or not ident:
        return False
    maintenant = maintenant or datetime.now()
    tous = _lire(racine, "appareils.json")
    e = tous.get(adresse, {}).get(_empreinte(ident))
    if not e or datetime.fromisoformat(e["expire"]) <= maintenant:
        return False
    if maintenant - datetime.fromisoformat(e["vu"]) > RAFRAICHIR_VU:
        e["vu"] = maintenant.isoformat(timespec="seconds")
        _ecrire(racine, "appareils.json", tous)
    return True


def appareils(racine: Path, adresse: str, ident_courant: str | None = None,
              maintenant: datetime | None = None) -> list[dict]:
    maintenant = maintenant or datetime.now()
    courant = _empreinte(ident_courant) if ident_courant else None
    liste = [{"cle": k, **v, "courant": k == courant} for k, v in _lire(racine, "appareils.json").get(adresse, {}).items()
             if datetime.fromisoformat(v["expire"]) > maintenant]
    liste.sort(key=lambda x: x["vu"], reverse=True)
    return sorted(liste, key=lambda x: not x["courant"])


def fermer_appareil(racine: Path, adresse: str, cle: str | None = None, ident: str | None = None) -> bool:
    """Déconnecte un appareil, désigné par sa clé (page « Mes appareils ») ou par l'identifiant de session."""
    cle = cle or (_empreinte(ident) if ident else None)
    tous = _lire(racine, "appareils.json")
    if not cle or cle not in tous.get(adresse, {}):
        return False
    del tous[adresse][cle]
    if not tous[adresse]:
        del tous[adresse]
    _ecrire(racine, "appareils.json", tous)
    return True


def fermer_tous(racine: Path, adresse: str) -> int:
    tous = _lire(racine, "appareils.json")
    n = len(tous.pop(adresse, {}))
    if n:
        _ecrire(racine, "appareils.json", tous)
    return n


def confirmation_recente(code_le: str | None, maintenant: datetime | None = None) -> bool:
    """Le dernier code saisi date-t-il de moins de 15 minutes ? (actions sensibles)"""
    if not code_le:
        return False
    try:
        return (maintenant or datetime.now()) - datetime.fromisoformat(code_le) < CONFIRMATION_VALABLE
    except ValueError:
        return False
