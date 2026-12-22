"""
dates.py — Les dates telles qu'on les écrit dans l'interface : « 30 juin 2027 », « 1er juillet 2027 ».

Le format court (30/06/2027) reste réservé aux tableaux denses et aux exports CSV (décision du 16/12/2026).
"""

from __future__ import annotations

from datetime import date

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


def longue(d: date | str | None) -> str:
    """« 30 juin 2027 » ; « 1er juillet 2027 » ; chaîne vide si pas de date."""
    if not d:
        return ""
    d = date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]} {d.year}"
