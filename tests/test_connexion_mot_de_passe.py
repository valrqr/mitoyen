"""Connexion par mot de passe unique : essais limités, noms des copropriétés (revue du 30/12)."""
import os
import tempfile

os.environ.setdefault("MOTEUR_TOKEN", "test-token")
os.environ.setdefault("MOTEUR_OUT_DIR", tempfile.mkdtemp())
os.environ.setdefault("MOTEUR_DATA_DIR", tempfile.mkdtemp())

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from moteur import interface as I  # noqa: E402
from moteur.api import app  # noqa: E402


@pytest.fixture(autouse=True)
def mot_de_passe(monkeypatch):
    monkeypatch.delenv("MITOYEN_ACCES", raising=False)
    monkeypatch.delenv("MITOYEN_DEMO", raising=False)
    I._ECHECS_MOT_DE_PASSE.clear()
    yield
    I._ECHECS_MOT_DE_PASSE.clear()


def test_trop_d_essais_bloque_meme_le_bon_mot_de_passe():
    n = TestClient(app)
    for _ in range(I.ESSAIS_MOT_DE_PASSE):
        assert "Mot de passe incorrect" in n.post("/app/connexion", data={"mot_de_passe": "faux"}).text
    r = n.post("/app/connexion", data={"mot_de_passe": os.environ["MOTEUR_TOKEN"]}, follow_redirects=False)
    assert r.status_code == 200 and "réessayez dans 15 minutes" in r.text


def test_reussite_remet_le_compteur_a_zero():
    n = TestClient(app)
    for _ in range(I.ESSAIS_MOT_DE_PASSE - 1):
        n.post("/app/connexion", data={"mot_de_passe": "faux"})
    r = n.post("/app/connexion", data={"mot_de_passe": os.environ["MOTEUR_TOKEN"]}, follow_redirects=False)
    assert r.status_code == 303
    assert not I._ECHECS_MOT_DE_PASSE


def test_vos_coproprietes_affiche_les_noms():
    n = TestClient(app)
    n.post("/app/connexion", data={"mot_de_passe": os.environ["MOTEUR_TOKEN"]})
    r = n.get("/app")
    assert "Résidence Les Mimosas" in r.text
    assert "<strong>mimosas</strong>" not in r.text
