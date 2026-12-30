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


# --------------------------------------------------------------------------- #
# Appareils connectés (30 jours) et code redemandé pour les actions sensibles
# --------------------------------------------------------------------------- #
def test_appareil_30_jours_et_empreinte_seule(racine):
    ident = acces.ouvrir_appareil(racine, "syndic@exemple.fr", "Mozilla/5.0 (Macintosh; Mac OS X) Firefox/130.0", T0)
    stocke = (Path(racine) / "_acces" / "appareils.json").read_text()
    assert ident not in stocke and "Firefox sur Mac" in stocke and "Mozilla" not in stocke
    assert acces.appareil_valide(racine, "syndic@exemple.fr", ident, T0 + timedelta(days=29))
    assert not acces.appareil_valide(racine, "syndic@exemple.fr", ident, T0 + timedelta(days=31))
    assert not acces.appareil_valide(racine, "autre@exemple.fr", ident, T0)


def test_fermer_un_ou_tous_et_retrait_du_compte(racine):
    a = acces.ouvrir_appareil(racine, "syndic@exemple.fr", "Chrome/120 Android", T0)
    b = acces.ouvrir_appareil(racine, "syndic@exemple.fr", "Safari iPhone", T0)
    liste = acces.appareils(racine, "syndic@exemple.fr", b, T0)
    assert [x["courant"] for x in liste] == [True, False]
    assert acces.fermer_appareil(racine, "syndic@exemple.fr", cle=liste[1]["cle"])
    assert not acces.appareil_valide(racine, "syndic@exemple.fr", a, T0)
    assert acces.appareil_valide(racine, "syndic@exemple.fr", b, T0)
    acces.retirer_acces(racine, "syndic@exemple.fr")
    assert not acces.appareil_valide(racine, "syndic@exemple.fr", b, T0)


def test_deconnecter_partout_prend_effet_aussitot(heberge):
    n1, _ = _connecter(heberge)
    n2, _ = _connecter(heberge)
    assert n1.get("/app/mimosas").status_code == 200
    page = n2.get("/app/appareils").text
    assert page.count("Déconnecter</button>") == 2 and "(cet appareil)" in page
    r = n2.post("/app/appareils/tous", follow_redirects=False)
    assert r.headers["location"] == "/app/connexion"
    assert "2 appareils déconnectés" in n2.get("/app/connexion").text
    assert n1.get("/app/mimosas", follow_redirects=False).status_code == 303   # l'autre appareil aussi
    assert n1.get("/copros/mimosas/fiche").status_code == 401                 # et par l'API


def test_se_deconnecter_retire_l_appareil(heberge):
    n, _ = _connecter(heberge)
    assert len(acces.appareils(A.DOSSIER_DATA, "syndic@exemple.fr")) >= 1
    avant = len(acces.appareils(A.DOSSIER_DATA, "syndic@exemple.fr"))
    n.post("/app/deconnexion")
    assert len(acces.appareils(A.DOSSIER_DATA, "syndic@exemple.fr")) == avant - 1


def test_acces_retire_pris_en_compte_sans_reconnexion(heberge):
    acces.donner_acces(A.DOSSIER_DATA, "syndic@exemple.fr", "tilleuls", "conseil")
    n, _ = _connecter(heberge)
    assert n.get("/app/tilleuls").status_code == 200
    acces.retirer_acces(A.DOSSIER_DATA, "syndic@exemple.fr", "tilleuls")
    assert n.get("/app/tilleuls").status_code == 404


def test_action_sensible_redemande_le_code(heberge, monkeypatch):
    n, _ = _connecter(heberge)
    assert n.get("/app/mimosas/coproprietaires/fiche.yaml").status_code == 200      # code saisi à l'instant
    monkeypatch.setattr(acces, "confirmation_recente", lambda code_le, maintenant=None: False)
    r = n.get("/app/mimosas/coproprietaires/fiche.yaml", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/app/confirmer?suite=/app/mimosas/coproprietaires/fiche.yaml"
    page = n.get(r.headers["location"]).text
    assert "Confirmer avec un code" in page
    assert n.post("/app/confirmer", data={"code": "000000"}).text.count("Code incorrect") == 1
    code = re.search(r"\b(\d{6})\b", heberge[-1][1]).group(1)
    monkeypatch.setattr(acces, "confirmation_recente", lambda code_le, maintenant=None: True)
    r = n.post("/app/confirmer", data={"code": code}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/app/mimosas/coproprietaires/fiche.yaml"


def test_pas_de_redirection_vers_un_autre_site(heberge, monkeypatch):
    monkeypatch.setattr(acces, "CODES_PAR_FENETRE", 10)
    n, _ = _connecter(heberge)
    for suite in ("https://exemple.com", "//exemple.com", "/app/../etc", "/autre"):
        n.get("/app/confirmer", params={"suite": suite})
        code = re.search(r"\b(\d{6})\b", heberge[-1][1]).group(1)
        r = n.post("/app/confirmer", data={"code": code}, follow_redirects=False)
        assert r.headers["location"] == "/app", suite


def test_routes_globales_reservees_a_la_cle_d_api(heberge):
    """Revue du 30/12 : un compte limité à « mimosas » ne voit pas les autres copros par les routes globales."""
    n, _ = _connecter(heberge)
    for url in ("/copros", "/echeancier", "/rappels-ag"):
        r = n.get(url)
        assert r.status_code == 401, url
        assert "tilleuls" not in r.text
    assert n.get("/copros/mimosas/echeancier").status_code == 200
    assert n.get("/copros/tilleuls/echeancier").status_code == 404
    cle = {"X-API-Key": os.environ["MOTEUR_TOKEN"]}
    assert "tilleuls" in TestClient(app).get("/echeancier", headers=cle).text     # n8n, inchangé
    assert TestClient(app).get("/copros", headers={"X-API-Key": "mauvaise"}).status_code == 401
