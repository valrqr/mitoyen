"""
agenda.py — Le calendrier de la copropriété : ce qui tombe à une date donnée, en un seul endroit.

    - evenements(...)  : assemblées, limites de convocation, appels de fonds, échéances de l'échéancier ;
    - mois(...)        : la grille d'un mois (semaines du lundi au dimanche) pour le tableau de bord ;
    - generer_ics(...) : le même calendrier au format iCalendar, pour un abonnement depuis un agenda
                         personnel (le lien secret se met à jour tout seul, sans réimporter de fichier).

Le lien d'abonnement est désactivé par défaut, comme les autres liens publics : un jeton dans
data/<copro>/agenda.json, que le syndic peut couper ou renouveler.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import secrets
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from rappel_ag import VTIMEZONE, RappelInvalide, _echapper, _plier, heure_de
from dates import longue

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


# --------------------------------------------------------------------------- #
# 1. Les événements
# --------------------------------------------------------------------------- #
def evenements(alertes: list[dict], ags: list[dict], appels: list[dict], calendriers: dict[str, dict],
               jour: date | None = None) -> list[dict]:
    """alertes : celles de l'échéancier (avec une date) ; ags : les AG non dépouillées ;
    appels : [{"trimestre", "date", "statut"}] ; calendriers : {id d'AG: calendrier légal}.
    → [{"date": date, "titre", "detail", "type", "niveau", "heure"?, "lieu"?, "uid"}], triés par date."""
    ev = []
    for a in ags:
        d = date.fromisoformat(a["date"])
        ev.append({"date": d, "titre": a["titre"], "detail": a["lieu"], "type": "ag", "niveau": "important",
                   "heure": a.get("heure"), "lieu": a["lieu"], "uid": f"ag-{a['id']}", "ag": a["id"]})
        cal = calendriers.get(a["id"])
        if cal:
            ev.append({"date": date.fromisoformat(cal["limite_notification"]),
                       "titre": "Dernier jour pour notifier les convocations",
                       "detail": f"{a['titre']} du {longue(d)}", "type": "ag", "niveau": "important",
                       "uid": f"ag-{a['id']}-convocations", "ag": a["id"]})
    for p in appels:
        ev.append({"date": p["date"], "titre": f"Appel de fonds du {p['trimestre']}"
                                              f"{'er' if p['trimestre'] == 1 else 'e'} trimestre exigible",
                   "detail": "Validé et envoyé" if p.get("statut") == "valide" else "À préparer et valider d'ici là",
                   "type": "appel", "niveau": "info" if p.get("statut") == "valide" else "important",
                   "uid": f"appel-{p['date']:%Y}-T{p['trimestre']}"})
    for a in alertes:
        if not a.get("date") or a["type"] == "impayes":
            continue
        ev.append({"date": date.fromisoformat(a["date"]), "titre": a["titre"], "detail": a["message"],
                   "type": a["type"], "niveau": a["niveau"],
                   "uid": f"{a['type']}-{hashlib.sha1(a['titre'].encode(), usedforsecurity=False).hexdigest()[:10]}"})
    if jour:                                   # à une semaine ou moins, une date à tenir devient urgente
        for e in ev:
            if e["niveau"] == "important" and 0 <= (e["date"] - jour).days <= 7:
                e["niveau"] = "urgent"
    ev.sort(key=lambda e: (e["date"], e["type"] != "ag"))
    return ev


# --------------------------------------------------------------------------- #
# 2. La grille d'un mois
# --------------------------------------------------------------------------- #
def mois(annee: int, num: int, ev: list[dict], jour: date) -> dict:
    """Semaines du lundi au dimanche ; chaque case : {date, du_mois, aujourdhui, evenements}."""
    par_jour: dict[date, list[dict]] = {}
    for e in ev:
        par_jour.setdefault(e["date"], []).append(e)
    semaines = []
    for semaine in calendar.Calendar(firstweekday=0).monthdatescalendar(annee, num):
        semaines.append([{"date": d, "du_mois": d.month == num, "aujourdhui": d == jour,
                          "evenements": par_jour.get(d, [])} for d in semaine])
    premier = date(annee, num, 1)
    precedent = (premier - timedelta(days=1)).replace(day=1)
    suivant = (premier + timedelta(days=32)).replace(day=1)
    return {"titre": f"{MOIS[num - 1]} {annee}", "semaines": semaines,
            "evenements": [e for e in ev if e["date"].year == annee and e["date"].month == num],
            "precedent": f"{precedent:%Y-%m}", "suivant": f"{suivant:%Y-%m}", "cle": f"{annee}-{num:02d}"}


# --------------------------------------------------------------------------- #
# 3. iCalendar
# --------------------------------------------------------------------------- #
def generer_ics(nom_copro: str, copro: str, ev: list[dict], maintenant: datetime | None = None) -> str:
    stamp = (maintenant or datetime.now(timezone.utc)).astimezone(timezone.utc)
    lignes = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Mitoyen//Calendrier de la copropriete//FR",
              "CALSCALE:GREGORIAN", "METHOD:PUBLISH", f"X-WR-CALNAME:{_echapper('Mitoyen – ' + nom_copro)}",
              "X-WR-TIMEZONE:Europe/Paris", "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
              "X-PUBLISHED-TTL:PT12H", *VTIMEZONE]
    for e in ev:
        lignes += ["BEGIN:VEVENT", f"UID:{e['uid']}-{copro}@mitoyen.app", f"DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}"]
        if e.get("heure"):
            try:
                h, m = heure_de(e["heure"])
            except RappelInvalide:
                h = None
        else:
            h = None
        if h is not None:
            debut = datetime(e["date"].year, e["date"].month, e["date"].day, h, m)
            lignes += [f"DTSTART;TZID=Europe/Paris:{debut:%Y%m%dT%H%M%S}",
                       f"DTEND;TZID=Europe/Paris:{debut + timedelta(hours=2):%Y%m%dT%H%M%S}"]
        else:
            lignes += [f"DTSTART;VALUE=DATE:{e['date']:%Y%m%d}",
                       f"DTEND;VALUE=DATE:{e['date'] + timedelta(days=1):%Y%m%d}", "TRANSP:TRANSPARENT"]
        lignes += [f"SUMMARY:{_echapper(e['titre'])}", f"DESCRIPTION:{_echapper(e.get('detail') or '')}"]
        if e.get("lieu"):
            lignes.append(f"LOCATION:{_echapper(e['lieu'])}")
        if e["niveau"] in ("urgent", "important") or e["type"] == "ag":
            lignes += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_echapper(e['titre'])}",
                       "TRIGGER:-P1D", "END:VALARM"]
        lignes.append("END:VEVENT")
    lignes.append("END:VCALENDAR")
    return "\r\n".join(p for l in lignes for p in _plier(l)) + "\r\n"


# --------------------------------------------------------------------------- #
# 4. Le lien d'abonnement (désactivé par défaut)
# --------------------------------------------------------------------------- #
def _fichier(racine: Path, copro: str) -> Path:
    return Path(racine) / copro / "agenda.json"


def reglages(racine: Path, copro: str) -> dict:
    f = _fichier(racine, copro)
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {"jeton": None, "actif": False}


def partager(racine: Path, copro: str, actif: bool, renouveler: bool = False) -> dict:
    r = reglages(racine, copro)
    if actif and (renouveler or not r.get("jeton")):
        r["jeton"] = secrets.token_urlsafe(16)
    r["actif"] = bool(actif)
    f = _fichier(racine, copro)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(r), encoding="utf-8")
    return r


def jeton_valide(racine: Path, copro: str, propose: str) -> bool:
    r = reglages(racine, copro)
    return bool(r.get("actif") and r.get("jeton")) and secrets.compare_digest(r["jeton"], propose or "")
