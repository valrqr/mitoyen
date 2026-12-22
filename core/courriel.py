"""
courriel.py — Envoyer un e-mail depuis l'application (codes de connexion, alertes).

Par un serveur SMTP avec STARTTLS, réglé par le fichier .env du service :
    SMTP_HOTE           ex. smtp.protonmail.ch
    SMTP_PORT           587 par défaut
    SMTP_UTILISATEUR    l'adresse d'envoi
    SMTP_MOT_DE_PASSE   secret : le jeton SMTP, jamais dans le dépôt
    SMTP_EXPEDITEUR     ex. « Mitoyen <contact@mitoyen.app> » (par défaut SMTP_UTILISATEUR)

Sans réglage, rien ne part : envoyer() lève CourrielIndisponible.
"""

from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage


class CourrielIndisponible(RuntimeError):
    pass


def configure() -> bool:
    return all(os.getenv(k) for k in ("SMTP_HOTE", "SMTP_UTILISATEUR", "SMTP_MOT_DE_PASSE"))


def envoyer(destinataire: str, objet: str, texte: str) -> None:
    if not configure():
        raise CourrielIndisponible("Envoi d'e-mails non configuré (SMTP_HOTE, SMTP_UTILISATEUR, SMTP_MOT_DE_PASSE).")
    m = EmailMessage()
    m["From"] = os.getenv("SMTP_EXPEDITEUR") or os.environ["SMTP_UTILISATEUR"]
    m["To"] = destinataire
    m["Subject"] = objet
    m.set_content(texte)
    try:
        with smtplib.SMTP(os.environ["SMTP_HOTE"], int(os.getenv("SMTP_PORT", "587")), timeout=20) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(os.environ["SMTP_UTILISATEUR"], os.environ["SMTP_MOT_DE_PASSE"])
            s.send_message(m)
    except (OSError, smtplib.SMTPException) as e:
        raise CourrielIndisponible(f"Envoi impossible : {type(e).__name__}") from e
