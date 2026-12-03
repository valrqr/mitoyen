"""Mode démonstration (moteur/demo.py) : bandeau, date fixe, entrée sans mot de passe, garde-fous."""
import io
import os
import tempfile

os.environ.setdefault("MOTEUR_TOKEN", "test-token")
os.environ.setdefault("MOTEUR_OUT_DIR", tempfile.mkdtemp())
os.environ.setdefault("MOTEUR_DATA_DIR", tempfile.mkdtemp())

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from moteur import demo  # noqa: E402
from moteur.api import app  # noqa: E402


@pytest.fixture
def mode_demo(monkeypatch):
    monkeypatch.setenv("MITOYEN_DEMO", "1")
    monkeypatch.delenv("MITOYEN_DEMO_OUVERTE", raising=False)
    monkeypatch.delenv("MITOYEN_DEMO_AU", raising=False)
    demo._envois.clear()
    yield monkeypatch
    demo._envois.clear()


def _connecte():
    n = TestClient(app)
    n.post("/app/connexion", data={"mot_de_passe": os.environ["MOTEUR_TOKEN"]})
    return n


def test_hors_demo_rien_ne_change(monkeypatch):
    monkeypatch.delenv("MITOYEN_DEMO", raising=False)
    page = _connecte().get("/app/mimosas").text
    assert "bandeau-demo" not in page
    assert TestClient(app).post("/app/connexion/demo").status_code == 404


def test_demo_fermee_mot_de_passe_bandeau_et_date(mode_demo):
    accueil = TestClient(app).get("/app/connexion").text
    assert "Mot de passe de la démo" in accueil and "Entrer dans la démo" not in accueil
    assert TestClient(app).post("/app/connexion/demo").status_code == 404
    n = _connecte()
    page = n.get("/app/mimosas").text
    assert "bandeau-demo" in page and "remises à zéro chaque nuit" in page
    assert "Revenir à aujourd" not in page            # la date de la démo est fixe
    mode_demo.setenv("MITOYEN_DEMO_AU", "2027-05-20")
    assert demo.jour().isoformat() == "2027-05-20"


def test_demo_ouverte_entree_en_un_clic(mode_demo):
    mode_demo.setenv("MITOYEN_DEMO_OUVERTE", "1")
    n = TestClient(app)
    assert "Entrer dans la démo" in n.get("/app/connexion").text
    r = n.post("/app/connexion/demo", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/app/mimosas"
    assert n.get("/app/mimosas").status_code == 200


def test_demo_refuse_fichiers_et_liens_publics(mode_demo):
    n = _connecte()
    r = n.post("/app/mimosas/impayes/releve", files={"fichier": ("r.csv", io.BytesIO(b"x"), "text/csv")})
    assert r.status_code == 403 and "dépôt de fichiers est désactivé" in r.text
    r = n.post("/app/mimosas/reglement/partage", data={"actif": "1"})
    assert r.status_code == 403 and "liens publics est désactivée" in r.text
    r = n.post("/app/mimosas/consultations/c1/lien/lot-1")
    assert r.status_code == 403


def test_demo_limite_les_envois(mode_demo):
    assert not any(demo.trop_d_envois("1.2.3.4", maintenant=0) for _ in range(demo.MAX_ENVOIS))
    assert demo.trop_d_envois("1.2.3.4", maintenant=1)
    assert not demo.trop_d_envois("5.6.7.8", maintenant=1)               # une autre adresse
    assert not demo.trop_d_envois("1.2.3.4", maintenant=demo.FENETRE + 2)  # la fenêtre est passée
