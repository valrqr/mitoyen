"""Les affiches du hall : français seul, ou français et anglais quand l'immeuble compte un meublé de tourisme."""
import io
import sys
from datetime import date
from pathlib import Path

import yaml
from pypdf import PdfReader

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "core"))
import affiche_hall  # noqa: E402
import meubles_tourisme  # noqa: E402
import papier  # noqa: E402
import signalements  # noqa: E402

FICHE = yaml.safe_load((RACINE / "config" / "mimosas.yaml").read_text(encoding="utf-8"))


def _texte(pdf: bytes) -> str:
    return " ".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)


def test_affiche_signalements_francais_seul_ou_bilingue():
    fr = _texte(signalements.affiche(FICHE, "https://exemple.org/s/x"))
    assert "Un problème dans" in fr and "A problem in the building" not in fr
    pdf = signalements.affiche(FICHE, "https://exemple.org/s/x", anglais=True)
    bi = _texte(pdf)
    assert "Un problème dans" in bi and "A problem in the building" in bi and "Gas smell or leak" in bi
    assert len(PdfReader(io.BytesIO(pdf)).pages) == 1


def test_affiche_meubles_tourisme_met_en_avant_le_rappel_en_anglais(tmp_path):
    chemin = meubles_tourisme.generer_affichage(FICHE, [], tmp_path / "mt.pdf", date(2027, 5, 20))
    texte = _texte(chemin.read_bytes())
    assert texte.index("Guests and residents alike") < texte.index("Voyageurs comme résidents")
    assert "Holiday rentals in this building" in texte and "Simon" not in texte


def test_affiche_du_hall_a4_et_a3(tmp_path):
    """Affiche permanente : semaine, signalements, règles de vie, syndic ; A3 et anglais seulement avec un meublé."""
    import pytest
    r = affiche_hall.enregistrer(tmp_path, "mimosas", {"ordures": ["lundi"]}, ["mardi"], "Sortir les bacs la veille.")
    reglement = {"valide_le": "2027-01-01", "themes": {
        "parties_communes": [{"regle": "Rien ne reste dans le hall.", "articles": ["5"]}],
        "charges": [{"regle": "Les charges suivent les tantièmes.", "articles": ["20"]}]}}
    with pytest.raises(affiche_hall.ReglagesInvalides):
        affiche_hall.generer(FICHE, r, reglement, "https://exemple.org/s/x", 0, tmp_path / "a3.pdf", "A3")
    a4 = PdfReader(str(affiche_hall.generer(FICHE, r, reglement, "https://exemple.org/s/x", 0, tmp_path / "a4.pdf")))
    t = a4.pages[0].extract_text()
    assert round(float(a4.pages[0].mediabox.width)) == 595
    assert "Chaque semaine" in t and "Ménage" in t and "Rien ne reste dans le hall." in t and "Votre syndic" in t
    assert "tantièmes" not in t                         # seules les règles de la vie quotidienne, par défaut
    assert "A problem in the building" not in t and "Guests and residents" not in t
    a3 = PdfReader(str(affiche_hall.generer(FICHE, r, reglement, "https://exemple.org/s/x", 1, tmp_path / "a3.pdf", "A3")))
    t = a3.pages[0].extract_text()
    assert round(float(a3.pages[0].mediabox.width)) == 1191                     # A3 paysage
    assert "A problem in the building" in t and "Guests and residents alike" in t


def test_regles_choisies_par_le_syndic(tmp_path):
    reglement = {"valide_le": "2027-01-01", "themes": {
        "nuisances": [{"regle": "Pas de bruit la nuit.", "articles": ["8"]}],
        "charges": [{"regle": "Les charges suivent les tantièmes.", "articles": ["20"]}]}}
    r = affiche_hall.enregistrer(tmp_path, "x", {}, [], regles=["charges:0"])
    assert [x["regle"] for x in affiche_hall.regles_choisies(reglement, r)] == ["Les charges suivent les tantièmes."]
    assert affiche_hall.regles_choisies({"themes": reglement["themes"]}, r) == []     # version non validée


def test_semaine_de_l_immeuble(tmp_path):
    r = affiche_hall.enregistrer(tmp_path, "x", {"ordures": ["jeudi", "lundi"], "verre": ["lundi"]}, ["mardi"])
    s = affiche_hall.semaine(r)
    assert s[0] == ["Ordures", "Verre"] and s[1] == ["Ménage"] and s[3] == ["Ordures"] and s[6] == []
