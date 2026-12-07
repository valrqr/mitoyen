"""Les affiches du hall : français seul, ou français et anglais quand l'immeuble compte un meublé de tourisme."""
import io
import sys
from datetime import date
from pathlib import Path

import yaml
from pypdf import PdfReader

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "core"))
import meubles_tourisme  # noqa: E402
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
