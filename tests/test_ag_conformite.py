"""Conformité de l'AG au guide Anah/Anil/CLCV 2024 : opposants d'une résolution rejetée (A1), unanimité (A2)."""
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))

import ag as assemblee  # noqa: E402
import vote  # noqa: E402
from fiche_copro import charger_fiche  # noqa: E402

FICHE = charger_fiche(Path(__file__).resolve().parent.parent / "config" / "mimosas.yaml")
PRESENTS = ["CP01", "CP02", "CP03", "CP04", "CP05", "CP07", "CP14"]


def _ag(resolutions):
    a = assemblee.creer_ag(Path(tempfile.mkdtemp()), "mimosas", FICHE, date(2027, 5, 20), "18h", "Salle",
                           resolutions, aujourd_hui=date(2026, 11, 18))
    assemblee.enregistrer_presences(FICHE, a, {c: {"mode": "present"} for c in PRESENTS})
    return a


# A1 ------------------------------------------------------------------------ #
def test_resolution_rejetee_les_votes_pour_sont_opposants():
    a = _ag([{"titre": "Ravalement", "majorite": "25"}])
    # Tout le monde contre sauf CP03 et CP14 : rejetée, sans passerelle
    dep = assemblee.depouiller(FICHE, a, {1: {"contre": ["CP01", "CP02", "CP04", "CP05", "CP07"]}})
    r = dep["resolutions"][0]
    assert not r["adoptee"]
    assert {p["id"] for p in r["opposants_42"]} == {"CP03", "CP14"}
    assert {"CP03", "CP14"} <= {p["id"] for p in dep["a_notifier"]}
    assert not {"CP01", "CP02"} & {p["id"] for p in dep["a_notifier"]}      # ont voté comme la décision


def test_resolution_adoptee_les_votes_contre_sont_opposants():
    a = _ag([{"titre": "Budget", "majorite": "24"}])
    dep = assemblee.depouiller(FICHE, a, {1: {"contre": ["CP05"]}})
    r = dep["resolutions"][0]
    assert r["adoptee"] and [p["id"] for p in r["opposants_42"]] == ["CP05"]


def test_second_vote_le_dernier_vote_fait_foi():
    a = _ag([{"titre": "Délégation au conseil syndical", "majorite": "25"}])
    # Premier vote manqué (passerelle 25-1), second vote à l'art. 24 rejeté : opposants = « pour » du second vote
    dep = assemblee.depouiller(FICHE, a, {1: {"contre": ["CP05"],
                                              "second_vote_24": {"contre": ["CP01", "CP02", "CP03", "CP04", "CP05"]}}})
    r = dep["resolutions"][0]
    assert not r["adoptee"]
    assert {p["id"] for p in r["opposants_42"]} == {"CP07", "CP14"}


def test_pv_mentionne_les_pour_d_une_resolution_rejetee(tmp_path):
    a = _ag([{"titre": "Ravalement", "majorite": "25"}])
    dep = assemblee.depouiller(FICHE, a, {1: {"contre": ["CP01", "CP02", "CP04", "CP05", "CP07"]}})
    from pypdf import PdfReader
    pdf = assemblee.generer_pv(FICHE, a, dep, tmp_path / "pv.pdf")
    texte = " ".join(p.extract_text() for p in PdfReader(pdf).pages)
    texte = " ".join(texte.split())
    assert "REJETÉE" in texte and "opposants à la décision" in texte


# A2 ------------------------------------------------------------------------ #
def test_unanimite_tous_les_coproprietaires_absents_compris():
    voix = {"a": 300, "b": 300, "c": 400}
    assert vote.decompter({"a": "pour", "b": "pour", "c": "pour"}, voix, "unanimite")["adoptee"]
    absent = vote.decompter({"a": "pour", "b": "pour"}, voix, "unanimite")
    assert not absent["adoptee"] and "absents compris" in absent["regle"]
    assert not vote.decompter({"a": "pour", "b": "pour", "c": "abstention"}, voix, "unanimite")["adoptee"]


def test_unanimite_dans_l_ag():
    a = _ag([{"titre": "Modification de la répartition des charges", "majorite": "unanimite"}])
    dep = assemblee.depouiller(FICHE, a, {1: {}})                # tous les présents pour, mais des absents
    r = dep["resolutions"][0]
    assert not r["adoptee"] and r["decompte"]["majorite"] == "unanimite"
    assert assemblee.MAJORITES["unanimite"].startswith("Unanimité")


# A4 ------------------------------------------------------------------------ #
def test_ordre_du_jour_minimal():
    import copy
    odj = assemblee.ordre_du_jour_type(FICHE)
    titres = [r["titre"] for r in odj]
    assert titres[0].startswith("Désignation du président de séance")
    fiche = copy.deepcopy(FICHE)
    fiche["seuils"] = {"consultation_conseil_syndical": None, "mise_en_concurrence": None}
    titres = [r["titre"] for r in assemblee.ordre_du_jour_type(fiche)]
    assert any("consultation du conseil syndical" in t for t in titres)
    assert any("mise en concurrence" in t for t in titres)
    fiche["seuils"] = {"consultation_conseil_syndical": 1500, "mise_en_concurrence": 3000}
    titres = [r["titre"] for r in assemblee.ordre_du_jour_type(fiche)]
    assert not any("mise en concurrence" in t for t in titres)


def test_syndic_propose_seulement_si_le_mandat_s_acheve():
    import copy
    fiche = copy.deepcopy(FICHE)
    fiche["gouvernance"]["syndic"]["fin_mandat"] = date(2029, 12, 31)
    loin = [r["titre"] for r in assemblee.ordre_du_jour_type(fiche, date_ag=date(2027, 5, 20))]
    proche = [r["titre"] for r in assemblee.ordre_du_jour_type(fiche, date_ag=date(2029, 5, 20))]
    assert not any("Désignation du syndic" in t for t in loin)
    assert any("Désignation du syndic" in t for t in proche)
