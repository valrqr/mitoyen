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

Fichiers, dans le dossier des données (droits 600) :
    _acces/comptes.json   {adresse: {"nom": str | None, "copros": {copro: rôle}}}
    _acces/codes.json     {adresse: {"hache", "expire", "essais", "demandes": [horodatages]}}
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
