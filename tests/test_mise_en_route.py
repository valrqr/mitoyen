"""Assistant de mise en route d'une copropriété (core/mise_en_route.py) : étapes, contrôles, création,
et toutes les pages de l'application sur la copropriété créée."""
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
import yaml  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import mise_en_route as MR  # noqa: E402
from moteur import api as A  # noqa: E402
from moteur.api import app  # noqa: E402

IMMEUBLE = {"nom": "Résidence Les Oliviers", "adresse": "5 rue des Exemples, 06000 Nice",
            "immatriculation": "AB1-234-567", "periode_construction": "1961 à 1974", "chauffage": "individuel",
            "batiments": "A", "exercice_debut": "01-01"}
LOTS = {"cle_1_libelle": "Charges générales", "cle_1_base": "1000",
        "lot_1_numero": "1", "lot_1_type": "appartement", "lot_1_desc": "T3", "lot_1_etage": "0", "lot_1_generales": "400",
        "lot_2_numero": "2", "lot_2_type": "appartement", "lot_2_desc": "T2", "lot_2_etage": "1", "lot_2_generales": "350",
        "lot_3_numero": "3", "lot_3_type": "appartement", "lot_3_desc": "Studio", "lot_3_etage": "1", "lot_3_generales": "200",
        "lot_4_numero": "4", "lot_4_type": "cave", "lot_4_desc": "Cave", "lot_4_etage": "-1", "lot_4_generales": "50"}
COPROS = {"cp_1_nom": "Martin Alice", "cp_1_email": "alice@exemple.fr", "cp_1_envoi": "email",
          "cp_2_nom": "Durand Paul", "cp_2_email": "", "cp_2_envoi": "courrier", "cp_2_grands_caracteres": "1",
          "proprietaire_lot_1": "1", "proprietaire_lot_2": "2", "proprietaire_lot_3": "2", "proprietaire_lot_4": "1"}
SYNDIC = {"syndic": "C01", "debut_mandat": "2027-01-01", "fin_mandat": "2029-12-31"}
BUDGET = {"exercice": "2027", "poste_1_libelle": "Assurance immeuble", "poste_1_cle": "generales", "poste_1_montant": "1200",
          "poste_2_libelle": "Électricité", "poste_2_cle": "generales", "poste_2_montant": "300",
          "fonds_cotisation": "100",
          "contrat_1_objet": "Assurance multirisque immeuble", "contrat_1_prestataire": "Assureur Exemple",
          "contrat_1_montant": "1200", "contrat_1_echeance": "2027-12-31", "contrat_1_preavis": "2", "contrat_1_tacite": "1"}


@pytest.fixture
def nav(monkeypatch, tmp_path):
    monkeypatch.setattr(A, "DOSSIER_CONFIG", tmp_path / "config")
    (tmp_path / "config").mkdir()
    n = TestClient(app)
    n.post("/app/connexion", data={"mot_de_passe": os.environ["MOTEUR_TOKEN"]})
    return n


def _demarrer(n):
    r = n.get("/app/nouvelle", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/depart")
    return r.headers["location"].split("/")[3]


def _remplir(n, ident, jusqua="budget"):
    for etape, donnees in (("depart", {"depart": "B"}), ("immeuble", IMMEUBLE), ("lots", LOTS),
                           ("coproprietaires", COPROS), ("syndic", SYNDIC), ("budget", BUDGET)):
        r = n.post(f"/app/nouvelle/{ident}/{etape}", data=donnees, follow_redirects=False)
        assert r.status_code == 303, (etape, r.text[:2000])
        if etape == jusqua:
            return r


def test_parcours_complet_et_pages(nav, tmp_path):
    ident = _demarrer(nav)
    r = _remplir(nav, ident)
    assert r.headers["location"].endswith("/verifier")
    page = nav.get(f"/app/nouvelle/{ident}/verifier").text
    assert "Tous les contrôles sont passés" in page
    assert "Retrouver le règlement de copropriété" in page  # point de départ B
    r = nav.post(f"/app/nouvelle/{ident}/creer", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/app/oliviers"
    fiche = yaml.safe_load((tmp_path / "config" / "oliviers.yaml").read_text(encoding="utf-8"))
    assert fiche["copropriete"]["nb_lots_principaux"] == 3 and fiche["copropriete"]["nb_lots_total"] == 4
    assert {l["numero"]: l["proprietaire"] for l in fiche["lots"]} == {1: "C01", 2: "C02", 3: "C02", 4: "C01"}
    assert fiche["appels_de_fonds"]["compte_separe"]["iban"] == "à compléter"
    assert MR.fiche_copro.valider(fiche).ok
    # Le brouillon est supprimé, la copropriété est utilisable partout
    assert nav.get(f"/app/nouvelle/{ident}/verifier").status_code == 404
    for chemin in ("", "/agenda", "/aide", "/impayes", "/appels", "/ag", "/coproprietaires", "/travaux", "/plan",
                   "/reglement", "/documents", "/obligations", "/releve", "/transmission", "/signalements",
                   "/comptes", "/comptes/pieces", "/comptes/annexes", "/ventes", "/bulletin", "/consultations",
                   "/absence"):
        r = nav.get(f"/app/oliviers{chemin}")
        assert r.status_code == 200, (chemin, r.text[-1500:])


def test_tantiemes_incoherents_refuses(nav):
    ident = _demarrer(nav)
    nav.post(f"/app/nouvelle/{ident}/depart", data={"depart": "A"})
    nav.post(f"/app/nouvelle/{ident}/immeuble", data=IMMEUBLE)
    r = nav.post(f"/app/nouvelle/{ident}/lots", data=dict(LOTS, lot_4_generales="60"))
    assert r.status_code == 422
    assert "les tantièmes des lots font 1010, la base indiquée est 1000" in r.text
    assert 'value="60"' in r.text  # la saisie est conservée


def test_fonds_travaux_sous_le_minimum(nav):
    ident = _demarrer(nav)
    _remplir(nav, ident, jusqua="syndic")
    r = nav.post(f"/app/nouvelle/{ident}/budget", data=dict(BUDGET, fonds_cotisation="50"))
    assert r.status_code == 422 and "minimum légal de 75.00 €" in r.text


def test_etapes_dans_l_ordre(nav):
    ident = _demarrer(nav)
    r = nav.get(f"/app/nouvelle/{ident}/budget", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/depart")
    assert nav.post(f"/app/nouvelle/{ident}/lots", data=LOTS).status_code == 404


def test_reprise_et_ajout_de_lignes(nav):
    ident = _demarrer(nav)
    nav.post(f"/app/nouvelle/{ident}/depart", data={"depart": "C"})
    nav.post(f"/app/nouvelle/{ident}/immeuble", data=IMMEUBLE)
    r = nav.get("/app/nouvelle", follow_redirects=False)  # reprise là où l'on s'était arrêté
    assert r.headers["location"] == f"/app/nouvelle/{ident}/lots"
    page = nav.post(f"/app/nouvelle/{ident}/lots", data=dict(LOTS, action="ajouter_lots", _lignes="6")).text
    assert 'name="lot_11_numero"' in page and 'name="lot_12_numero"' not in page
    assert 'value="Résidence Les Oliviers"' in nav.get(f"/app/nouvelle/{ident}/immeuble").text


def test_identifiant_deja_pris_ou_reserve(nav, tmp_path):
    (tmp_path / "config" / "oliviers.yaml").write_text("x: 1", encoding="utf-8")
    assert MR.slug_propose("Résidence Les Oliviers", {"oliviers"}) == "oliviers-2"
    assert MR.slug_propose("Nouvelle", set()) == "nouvelle-2"
    ident = _demarrer(nav)
    nav.post(f"/app/nouvelle/{ident}/depart", data={"depart": "A"})
    r = nav.post(f"/app/nouvelle/{ident}/immeuble", data=dict(IMMEUBLE, identifiant="oliviers"))
    assert r.status_code == 422 and "déjà pris" in r.text


def test_brouillon_d_un_autre_compte_invisible(tmp_path):
    ident = MR.nouveau(tmp_path, "alice@exemple.fr")
    with pytest.raises(KeyError):
        MR.charger(tmp_path, ident, "bob@exemple.fr")
    with pytest.raises(KeyError):
        MR.charger(tmp_path, "../../etc/passwd", "alice@exemple.fr")


def test_aucune_saisie_bancaire(nav):
    ident = _demarrer(nav)
    _remplir(nav, ident)
    for etape in ("immeuble", "lots", "coproprietaires", "syndic", "budget", "verifier"):
        page = nav.get(f"/app/nouvelle/{ident}/{etape}").text.lower()
        assert 'name="iban' not in page and 'name="bic' not in page


def test_sans_connexion(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "DOSSIER_CONFIG", tmp_path)
    r = TestClient(app).get("/app/nouvelle", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/app/connexion"
