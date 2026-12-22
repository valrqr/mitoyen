"""Connexion par code e-mail de l'offre hébergée (core/acces.py, MITOYEN_ACCES=code)."""
import os
import re
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("MOTEUR_TOKEN", "test-token")
os.environ.setdefault("MOTEUR_OUT_DIR", tempfile.mkdtemp())
os.environ.setdefault("MOTEUR_DATA_DIR", tempfile.mkdtemp())

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from moteur import api as A  # noqa: E402

acces = A.acces
from moteur.api import app  # noqa: E402

SECRET = "secret-de-test"
T0 = datetime(2027, 1, 10, 9, 0)


# --------------------------------------------------------------------------- #
# Le module
# --------------------------------------------------------------------------- #
@pytest.fixture
def racine(tmp_path):
    acces.donner_acces(tmp_path, "Syndic@Exemple.fr ", "mimosas", "syndic", "Claire Martin")
    return tmp_path


def test_adresse_normalisee_et_invalide(racine):
    assert acces.copros_de(racine, "syndic@exemple.fr") == {"mimosas": "syndic"}
    with pytest.raises(acces.AccesInvalide):
        acces.normaliser("pas-une-adresse")
    with pytest.raises(acces.AccesInvalide):
        acces.donner_acces(racine, "a@b.fr", "mimosas", "president")


def test_code_valable_une_seule_fois_et_stocke_hache(racine):
    code = acces.demander_code(racine, SECRET, "syndic@exemple.fr", T0)
    assert re.fullmatch(r"\d{6}", code)
    stocke = (Path(racine) / "_acces" / "codes.json").read_text()
    assert code not in stocke
    assert oct(os.stat(Path(racine) / "_acces" / "codes.json").st_mode)[-3:] == "600"
    assert acces.verifier_code(racine, SECRET, "SYNDIC@exemple.fr", code[:3] + " " + code[3:], T0)["copros"] == {"mimosas": "syndic"}
    assert acces.verifier_code(racine, SECRET, "syndic@exemple.fr", code, T0) is None      # déjà utilisé


def test_code_expire_apres_dix_minutes(racine):
    code = acces.demander_code(racine, SECRET, "syndic@exemple.fr", T0)
    assert acces.verifier_code(racine, SECRET, "syndic@exemple.fr", code, T0 + timedelta(minutes=11)) is None


def test_cinq_essais_au_plus(racine):
    code = acces.demander_code(racine, SECRET, "syndic@exemple.fr", T0)
    faux = "000000" if code != "000000" else "111111"
    for _ in range(acces.ESSAIS_MAX):
        assert acces.verifier_code(racine, SECRET, "syndic@exemple.fr", faux, T0) is None
    assert acces.verifier_code(racine, SECRET, "syndic@exemple.fr", code, T0) is None      # bloqué


def test_adresse_inconnue_et_limite_de_demandes(racine):
    assert acces.demander_code(racine, SECRET, "inconnu@exemple.fr", T0) is None
    for i in range(acces.CODES_PAR_FENETRE):
        assert acces.demander_code(racine, SECRET, "syndic@exemple.fr", T0 + timedelta(minutes=i))
    assert acces.demander_code(racine, SECRET, "syndic@exemple.fr", T0 + timedelta(minutes=5)) is None
    assert acces.demander_code(racine, SECRET, "syndic@exemple.fr", T0 + timedelta(minutes=20))


def test_retirer_acces(racine):
    acces.donner_acces(racine, "syndic@exemple.fr", "tilleuls", "conseil")
    acces.retirer_acces(racine, "syndic@exemple.fr", "mimosas")
    assert acces.copros_de(racine, "syndic@exemple.fr") == {"tilleuls": "conseil"}
    acces.retirer_acces(racine, "syndic@exemple.fr")
    assert acces.compte(racine, "syndic@exemple.fr") is None


# --------------------------------------------------------------------------- #
# L'interface
# --------------------------------------------------------------------------- #
@pytest.fixture
def heberge(monkeypatch):
    monkeypatch.setenv("MITOYEN_ACCES", "code")
    monkeypatch.delenv("MITOYEN_DEMO", raising=False)
    envoyes = []
    monkeypatch.setattr(A.courriel, "envoyer", lambda a, objet, texte: envoyes.append((a, texte)))
    acces.donner_acces(A.DOSSIER_DATA, "syndic@exemple.fr", "mimosas", "syndic")
    yield envoyes
    acces.retirer_acces(A.DOSSIER_DATA, "syndic@exemple.fr")


def _connecter(envoyes, adresse="syndic@exemple.fr"):
    n = TestClient(app)
    r = n.post("/app/connexion/code/demande", data={"adresse": adresse})
    assert "Si cette adresse a accès à Mitoyen" in r.text
    code = re.search(r"\b(\d{6})\b", envoyes[-1][1]).group(1)
    return n, n.post("/app/connexion/code", data={"code": code}, follow_redirects=False)


def test_connexion_par_code_et_copros_du_compte(heberge):
    page = TestClient(app).get("/app/connexion").text
    assert "Recevoir un code" in page and "Mot de passe du syndic" not in page
    n, r = _connecter(heberge)
    assert r.status_code == 303 and r.headers["location"] == "/app"
    assert n.get("/app/mimosas").status_code == 200
    assert n.get("/app/tilleuls").status_code == 404                       # pas la copropriété d'un autre
    assert n.get("/copros/tilleuls/fiche").status_code == 404              # ni par l'API avec la session


def test_meme_reponse_pour_une_adresse_inconnue(heberge):
    r = TestClient(app).post("/app/connexion/code/demande", data={"adresse": "inconnu@exemple.fr"})
    assert "Si cette adresse a accès à Mitoyen" in r.text and heberge == []


def test_mauvais_code_et_mot_de_passe_desactive(heberge):
    n = TestClient(app)
    n.post("/app/connexion/code/demande", data={"adresse": "syndic@exemple.fr"})
    r = n.post("/app/connexion/code", data={"code": "12345a"})
    assert "Code incorrect ou expiré" in r.text
    assert n.get("/app/mimosas", follow_redirects=False).status_code == 303
    assert TestClient(app).post("/app/connexion", data={"mot_de_passe": os.environ["MOTEUR_TOKEN"]}).status_code == 404


def test_echec_d_envoi_annonce(heberge, monkeypatch):
    def panne(*a):
        raise A.courriel.CourrielIndisponible("test")
    monkeypatch.setattr(A.courriel, "envoyer", panne)
    r = TestClient(app).post("/app/connexion/code/demande", data={"adresse": "syndic@exemple.fr"})
    assert "envoi du code a échoué" in r.text


def test_auto_hebergement_inchange(monkeypatch):
    monkeypatch.delenv("MITOYEN_ACCES", raising=False)
    n = TestClient(app)
    assert "Recevoir un code" not in n.get("/app/connexion").text
    n.post("/app/connexion", data={"mot_de_passe": os.environ["MOTEUR_TOKEN"]})
    assert n.get("/app/tilleuls").status_code == 200
    assert TestClient(app).post("/app/connexion/code/demande", data={"adresse": "a@b.fr"}).status_code == 404
