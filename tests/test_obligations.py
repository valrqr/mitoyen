"""Les obligations légales de l'immeuble."""
import copy
import sys
from datetime import date
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "core"))
import fiche_copro  # noqa: E402
import obligations as O  # noqa: E402

JOUR = date(2026, 11, 30)


@pytest.fixture
def fiche():
    return copy.deepcopy(fiche_copro.charger_fiche(RACINE / "config" / "mimosas.yaml"))


def _par_id(liste):
    return {x["id"]: x for x in liste}


def test_mimosas_sans_declaration(fiche):
    o = _par_id(O.evaluer(fiche, {}, JOUR))
    assert o["registre"]["statut"] == "en_retard" and "20 juillet 2026" in o["registre"]["detail"]
    assert o["pv_notifie"]["statut"] == "en_retard"
    assert o["dpe_collectif"]["statut"] == "a_faire"            # permis avant 2013, pas encore réalisé
    assert o["pppt"]["statut"] == "a_jour" and o["amiante"]["statut"] == "a_jour"
    assert o["ascenseur_contrat"]["statut"] == "a_jour" and o["ascenseur_controle"]["statut"] == "a_verifier"
    assert o["chaudiere"]["statut"] == "non_concerne" and o["ifc"]["statut"] == "non_concerne"
    assert o["fonds_travaux"]["statut"] == "a_jour" and o["assurance_rc"]["statut"] == "a_jour"
    r = O.resume(O.evaluer(fiche, {}, JOUR))
    assert r["total"] == 11 and r["en_retard"] == 3


def test_declarations_et_journal(tmp_path, fiche):
    with pytest.raises(O.DeclarationInvalide, match="inconnue"):
        O.declarer(tmp_path, "c", "rien", JOUR, fait_le="2026-06-01")
    with pytest.raises(O.DeclarationInvalide, match="futur"):
        O.declarer(tmp_path, "c", "registre", JOUR, fait_le="2027-01-01")
    with pytest.raises(O.DeclarationInvalide, match="pourquoi"):
        O.declarer(tmp_path, "c", "ifc", JOUR, non_concerne="non")
    O.declarer(tmp_path, "c", "registre", JOUR, fait_le="2026-06-10", note="Attestation téléchargée")
    O.declarer(tmp_path, "c", "ascenseur_controle", JOUR, fait_le="2021-03-01")
    O.declarer(tmp_path, "c", "carnet_entretien", JOUR, fait_le="2026-09-01")
    o = _par_id(O.evaluer(fiche, O.declarations(tmp_path, "c"), JOUR))
    assert o["registre"]["statut"] == "a_jour" and o["registre"]["declaration"]["note"] == "Attestation téléchargée"
    assert o["ascenseur_controle"]["statut"] == "en_retard" and "1er mars 2026" in o["ascenseur_controle"]["detail"]
    assert o["carnet_entretien"]["statut"] == "a_jour"
    # Une déclaration plus récente remplace la précédente ; le journal garde tout
    O.declarer(tmp_path, "c", "ascenseur_controle", JOUR, fait_le="2026-04-15")
    assert _par_id(O.evaluer(fiche, O.declarations(tmp_path, "c"), JOUR))["ascenseur_controle"]["statut"] == "a_jour"
    assert len(O.journal(tmp_path, "c")) == 4
    # Non concerné, avec sa raison
    O.declarer(tmp_path, "c", "dpe_collectif", JOUR, non_concerne="Permis de construire déposé en 2014, fiche à corriger")
    x = _par_id(O.evaluer(fiche, O.declarations(tmp_path, "c"), JOUR))["dpe_collectif"]
    assert x["statut"] == "non_concerne" and "2014" in x["detail"]


def test_regles_selon_l_immeuble(fiche):
    f = copy.deepcopy(fiche)
    f["copropriete"].update(periode_construction="à partir de 2011", chauffage="collectif", nb_lots_total=8)
    f["equipements"] = [e for e in f["equipements"] if e["id"] != "ascenseur"]
    f["diagnostics"] = []
    o = _par_id(O.evaluer(f, {}, JOUR))
    assert o["dpe_collectif"]["concerne"] == "a_verifier"        # 2011 ou 2012 : avant 2013, ou pas
    assert o["amiante"]["statut"] == "non_concerne"
    assert o["ascenseur_controle"]["statut"] == "non_concerne" and o["ascenseur_contrat"]["statut"] == "non_concerne"
    assert o["chaudiere"]["statut"] == "a_verifier" and o["ifc"]["statut"] == "a_verifier"
    assert "unanimité" in o["fonds_travaux"]["detail"]
    f["copropriete"]["annee_permis_construire"] = 2018
    o = _par_id(O.evaluer(f, {}, JOUR))
    assert o["dpe_collectif"]["statut"] == "non_concerne" and o["fonds_travaux"]["statut"] == "non_concerne"
    assert o["pppt"]["statut"] == "non_concerne"
    # Plan de travaux adopté : le minimum du fonds de travaux suit aussi 2,5 % du plan
    g = copy.deepcopy(fiche)
    g["plan_travaux"]["statut"] = "adopte"
    x = _par_id(O.evaluer(g, {}, JOUR))["fonds_travaux"]
    assert x["statut"] == "a_faire" and "2 775" in x["detail"]   # 2,5 % de 111 000 €


def test_alertes_sans_doublon(fiche):
    a = O.alertes(fiche, O.evaluer(fiche, {}, JOUR), JOUR, 120)
    titres = [x["titre"] for x in a]
    assert "Mise à jour annuelle du registre des copropriétés" in titres and "DPE collectif" not in titres
    assert any(x["niveau"] == "info" and "à vérifier" in x["titre"] for x in a)
    assert all(x["type"] == "obligation" for x in a)


def test_plomb_selon_annee(fiche):
    assert _par_id(O.evaluer(fiche, {}, JOUR))["plomb"]["statut"] == "non_concerne"
    fiche["copropriete"]["annee_permis_construire"] = 1930
    p = _par_id(O.evaluer(fiche, {}, JOUR))["plomb"]
    assert p["concerne"] == "oui" and p["statut"] in ("a_faire", "en_retard")
    fiche["diagnostics"] = fiche.get("diagnostics", []) + [{"id": "crep", "realise_le": "2008-05-02"}]
    assert _par_id(O.evaluer(fiche, {}, JOUR))["plomb"]["statut"] == "a_jour"


def test_pv_date_du_module_ag(fiche):
    sans = _par_id(O.evaluer(fiche, {}, JOUR))["pv_notifie"]
    ags = [{"date": "2026-11-20", "titre": "AG", "nb_resolutions": 3, "depouillee": True},
           {"date": "2027-04-17", "titre": "AG future", "nb_resolutions": 3, "depouillee": False}]
    avec = _par_id(O.evaluer(fiche, {}, JOUR, ags))["pv_notifie"]
    assert avec["echeance"] != sans["echeance"] and avec["echeance"] == "2026-12-20"


def test_minimum_fonds_travaux_et_resolutions(fiche):
    cinq = O.minimum_fonds_travaux(fiche)
    fiche["plan_travaux"] = {"statut": "adopte", "lignes": [{"montant": 10_000_000}]}
    assert O.minimum_fonds_travaux(fiche) == 250_000 > cinq
    res = O.resolutions(O.evaluer(fiche, {}, JOUR))
    dpe = next(r for r in res if r["obligation"] == "dpe_collectif")
    assert dpe["majorite"] == "24" and "[prestataire]" in dpe["texte"]
    assert all(r["obligation"] in O.RESOLUTIONS for r in res)
