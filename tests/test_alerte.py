"""Alerte e-mail à chaque erreur serveur (core/alerte.py) : contenu sans données, limites d'envoi."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("MOTEUR_TOKEN", "test-token")
os.environ.setdefault("MOTEUR_OUT_DIR", tempfile.mkdtemp())
os.environ.setdefault("MOTEUR_DATA_DIR", tempfile.mkdtemp())

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import alerte  # noqa: E402
import courriel  # noqa: E402
from moteur.api import app  # noqa: E402

SMTP = {"SMTP_HOTE": "smtp.exemple.test", "SMTP_UTILISATEUR": "contact@exemple.test",
        "SMTP_MOT_DE_PASSE": "x", "ALERTE_ADRESSE": "admin@exemple.test"}


@app.get("/essai-alerte/{copro}")
def _route_qui_plante(copro: str):
    raise ValueError(f"Mme Dupont, lot 12, copro {copro}")


# la route d'essai doit passer avant les routes génériques de l'application
app.router.routes.insert(0, app.router.routes.pop())


@pytest.fixture
def envois(monkeypatch):
    for k, v in SMTP.items():
        monkeypatch.setenv(k, v)
    alerte.reinitialiser()
    boite = []
    monkeypatch.setattr(courriel, "envoyer", lambda dest, objet, texte: boite.append((dest, objet, texte)))
    yield boite
    alerte.reinitialiser()


def _erreur():
    try:
        raise ValueError("Mme Dupont, lot 12, 3 400 € d'impayés")
    except ValueError as e:
        return e


def test_rien_sans_reglage(monkeypatch):
    monkeypatch.delenv("ALERTE_ADRESSE", raising=False)
    assert not alerte.active()
    assert alerte.signaler(_erreur(), "GET", "/app/{copro}", attendre=True) is False


def test_message_sans_donnees(envois):
    assert alerte.signaler(_erreur(), "POST", "/app/{copro}/impayes", attendre=True)
    dest, objet, texte = envois[0]
    assert dest == "admin@exemple.test"
    assert "ValueError" in objet and "/app/{copro}/impayes" in objet
    assert "test_alerte.py" in texte and "_erreur" in texte
    for interdit in ("Dupont", "lot 12", "3 400"):
        assert interdit not in objet and interdit not in texte


def test_meme_erreur_une_fois_par_heure(envois):
    e = _erreur()
    assert alerte.signaler(e, "GET", "/r", attendre=True, maintenant=1000)
    assert not alerte.signaler(e, "GET", "/r", attendre=True, maintenant=1500)
    assert not alerte.signaler(e, "GET", "/r", attendre=True, maintenant=2000)
    assert alerte.signaler(e, "GET", "/r", attendre=True, maintenant=1000 + 3601)
    assert len(envois) == 2
    assert "2 autre(s) erreur(s) retenue(s)" in envois[1][2]


def test_plafond_par_heure(envois, monkeypatch):
    compteur = iter(range(100))
    monkeypatch.setattr(alerte, "signature", lambda exc: f"erreur-{next(compteur)}")
    for i in range(15):
        alerte.signaler(_erreur(), "GET", "/r", attendre=True, maintenant=5000 + i)
    assert len(envois) == alerte.MAX_PAR_HEURE


def test_erreur_reelle_de_route(envois):
    c = TestClient(app, raise_server_exceptions=False)
    assert c.get("/essai-alerte/mimosas").status_code == 500
    for _ in range(50):  # l'envoi part dans un fil séparé
        if envois:
            break
        import time
        time.sleep(0.02)
    dest, objet, texte = envois[0]
    assert "/essai-alerte/{copro}" in objet
    for interdit in ("mimosas", "Dupont", "lot 12"):
        assert interdit not in objet and interdit not in texte


def test_echec_smtp_sans_effet(envois, monkeypatch):
    def panne(*a):
        raise courriel.CourrielIndisponible("Envoi impossible : TimeoutError")
    monkeypatch.setattr(courriel, "envoyer", panne)
    assert alerte.signaler(_erreur(), "GET", "/r", attendre=True)  # pas d'exception remontée


def test_http_exception_ne_declenche_rien(envois):
    c = TestClient(app, raise_server_exceptions=False)
    c.get("/une-adresse-qui-nexiste-pas")
    assert envois == []
