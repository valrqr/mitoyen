"""Comptabilité, étapes 4 et 5 : clôture de l'exercice et export. python -m pytest tests/test_cloture.py"""
import csv
import io
import sys
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import annexes  # noqa: E402
import compta  # noqa: E402
import export_compta  # noqa: E402
from test_compta import FICHE, _sources  # noqa: E402

D = Decimal


def _cloture(exercice=2027, approuve="2028-03-15"):
    du, au = annexes.periode(FICHE, exercice)
    # Les clés des charges sans clé propre : celles du budget de l'exercice, comme dans les annexes
    cpc = annexes._cle_par_compte(compta.budgets(FICHE, Path("/nonexistent"), "m").get(exercice))
    return {"exercice": exercice, "du": du, "au": au, "approuve_le": approuve, "cloture_le": approuve,
            "empreinte": "", "cle_par_compte": cpc}


def _journal(tmp_path, clos=False):
    # _sources ajoute ses factures à chaque appel : un dossier neuf par journal
    tmp_path = tmp_path / ("clos" if clos else "ouvert")
    tmp_path.mkdir(exist_ok=True)
    if (tmp_path / "m").exists():
        import shutil
        shutil.rmtree(tmp_path / "m")
    src, ops, st = _sources(tmp_path)
    if clos:
        src["clotures"] = [_cloture()]
    return compta.journal(FICHE, src), ops, st


def test_repartition_solde_les_charges_et_produits(tmp_path):
    E, _, _ = _journal(tmp_path, clos=True)
    cl = next(e for e in E if e["source"] == "cloture")
    assert cl["piece"] == "CL2027" and cl["date"] == "2027-12-31"
    b = compta.balance(E)
    # Les comptes de charges et de produits courants sont soldés par la répartition
    assert all(v["solde"] == 0 for c, v in b.items() if c[0] in "67")
    assert sum(v["debit"] for v in b.values()) == sum(v["credit"] for v in b.values())
    # Le résultat (612 € de charges − 580 € de provisions) passe sur les comptes des copropriétaires
    avant = compta.balance(_journal(tmp_path)[0])
    delta = sum(b[c]["solde"] for c in b if c.startswith("4501")) - sum(avant[c]["solde"] for c in avant if c.startswith("4501"))
    assert delta == D("612") - D("580")


def test_annexe_1_identique_avant_et_apres_cloture(tmp_path):
    E0, ops, st = _journal(tmp_path)
    E1, _, _ = _journal(tmp_path, clos=True)
    r0 = annexes.annexes(FICHE, E0, st, 2027, ops, compta.budgets(FICHE, tmp_path, "m"), date(2028, 3, 20))
    r1 = annexes.annexes(FICHE, E1, {**st, "clotures": [_cloture()]}, 2027, ops,
                         compta.budgets(FICHE, tmp_path, "m"), date(2028, 3, 20))
    assert r0["annexes"][0]["listes"] == r1["annexes"][0]["listes"]
    assert r0["annexes"][1]["lignes"] == r1["annexes"][1]["lignes"]      # le réalisé ignore l'écriture de clôture
    assert r1["cloture"]["exercice"] == 2027 and r0["cloture"] is None
    # L'exercice suivant part des comptes répartis : sa colonne N-1 reprend l'état à la clôture
    r2 = annexes.annexes(FICHE, E1, {**st, "clotures": [_cloture()]}, 2028, ops,
                         compta.budgets(FICHE, tmp_path, "m"), date(2029, 3, 1))
    a1 = r2["annexes"][0]
    tot = next(l for l in a1["lignes"] if l["libelle"].startswith("Total général : trésorerie"))["valeurs"]
    assert tot[0] == tot[1]
    c = {x["controle"]: x for x in r2["controles"]}
    assert c["Annexe 1 : trésorerie + créances = fonds + dettes"]["ok"]


def test_empreinte_signale_une_modification(tmp_path):
    E, _, st = _journal(tmp_path, clos=True)
    cl = {**_cloture(), "empreinte": compta.empreinte(E, "2027-12-31")}
    assert compta.empreinte(E, "2027-12-31") == compta.empreinte(_journal(tmp_path)[0], "2027-12-31")
    c = {x["controle"]: x for x in compta.controles(E, [], st["ouverture"], [cl])}
    assert c["Exercice 2027 clos : comptes inchangés depuis la clôture"]["ok"]
    E2 = E + [compta._ecriture("2027-06-01", "Ajout tardif", "X1", [("615", D("10"), D("0")), ("471", D("0"), D("10"))], "banque")]
    c = {x["controle"]: x for x in compta.controles(E2, [], st["ouverture"], [cl])}
    assert not c["Exercice 2027 clos : comptes inchangés depuis la clôture"]["ok"]


def test_cloturer_dans_les_regles(tmp_path, monkeypatch):
    E, _, _ = _journal(tmp_path)
    compta.definir_ouverture(tmp_path, "m", date(2027, 1, 1), "1000", {})
    pret = {"pret": True, "controles": [{"controle": "x", "ok": True, "detail": ""}],
            "annexes": [{"listes": {"debiteurs": [("Martin", D("10"))], "crediteurs": []}}]}
    monkeypatch.setattr(annexes, "calculer", lambda *a, **k: pret)
    monkeypatch.setattr(compta, "journal_complet", lambda *a, **k: E)
    with pytest.raises(compta.ComptaInvalide, match="après la fin"):
        compta.cloturer_exercice(FICHE, tmp_path, tmp_path, "m", 2027, date(2027, 12, 31), date(2028, 4, 1))
    with pytest.raises(compta.ComptaInvalide, match="futur"):
        compta.cloturer_exercice(FICHE, tmp_path, tmp_path, "m", 2027, date(2028, 5, 1), date(2028, 4, 1))
    c = compta.cloturer_exercice(FICHE, tmp_path, tmp_path, "m", 2027, date(2028, 3, 15), date(2028, 4, 1))
    assert c["empreinte"] and c["debiteurs"] == {"Martin": "10"}
    with pytest.raises(compta.ComptaInvalide, match="déjà clos"):
        compta.cloturer_exercice(FICHE, tmp_path, tmp_path, "m", 2027, date(2028, 3, 15), date(2028, 4, 1))
    with pytest.raises(compta.ComptaInvalide, match="dans l'ordre"):
        compta.cloturer_exercice(FICHE, tmp_path, tmp_path, "m", 2029, date(2030, 3, 15), date(2030, 4, 1))
    # Verrous : plus de pièce datée de l'exercice clos, plus de soldes d'ouverture modifiés
    with pytest.raises(compta.ComptaInvalide, match="est clos"):
        compta.ajouter_facture(tmp_path, "m", "Plombier", date(2027, 11, 3), "90", "615", "Fuite")
    compta.ajouter_facture(tmp_path, "m", "Plombier", date(2028, 1, 3), "90", "615", "Fuite")
    with pytest.raises(compta.ComptaInvalide, match="déjà clos"):
        compta.definir_ouverture(tmp_path, "m", date(2027, 1, 1), "1000", {})
    # Contrôles en défaut : la clôture est refusée, avec la liste de ce qui reste
    monkeypatch.setattr(annexes, "calculer", lambda *a, **k: {**pret, "pret": False, "controles": [
        {"controle": "Compte d'attente soldé", "ok": False, "detail": ""}]})
    with pytest.raises(compta.ComptaInvalide, match="Compte d'attente"):
        compta.cloturer_exercice(FICHE, tmp_path, tmp_path, "m", 2028, date(2029, 3, 15), date(2029, 4, 1))


def test_rouvrir(tmp_path):
    compta._ecrire(compta.dossier(tmp_path, "m") / "clotures.json", [_cloture(2027), _cloture(2028, "2029-03-01")])
    with pytest.raises(compta.ComptaInvalide, match="dernier"):
        compta.rouvrir_exercice(tmp_path, "m", 2027, "erreur")
    with pytest.raises(compta.ComptaInvalide, match="pourquoi"):
        compta.rouvrir_exercice(tmp_path, "m", 2028, "  ")
    compta.rouvrir_exercice(tmp_path, "m", 2028, "Facture en double", date(2029, 4, 2))
    assert [c["exercice"] for c in compta.charger(tmp_path, "m")["clotures"]] == [2027]
    h = compta.historique_clotures(tmp_path, "m")
    assert h[-1] == {"action": "reouverture", "exercice": 2028, "le": "2029-04-02", "motif": "Facture en double"}


def test_export_archive(tmp_path):
    E, ops, st = _journal(tmp_path, clos=True)
    ctrl = compta.controles(E, ops, st["ouverture"])
    z = zipfile.ZipFile(io.BytesIO(export_compta.archive(FICHE, E, 2027, "2027-01-01", "2027-12-31", ctrl,
                                                         _cloture(), b"%PDF-1.4", date(2028, 4, 1))))
    assert set(z.namelist()) == {"journal_2027.txt", "balance_2027.csv", "grand_livre_2027.csv", "annexes_2027.pdf",
                                 "LISEZMOI.txt"}
    fec = z.read("journal_2027.txt").decode().splitlines()
    assert fec[0].split("\t") == export_compta.COLONNES_FEC
    lignes = [l.split("\t") for l in fec[1:]]
    assert all(len(l) == 18 for l in lignes)
    deb = sum(D(l[11].replace(",", ".")) for l in lignes)
    cred = sum(D(l[12].replace(",", ".")) for l in lignes)
    assert deb == cred > 0
    assert any(l[0] == "CL" and l[8] == "CL2027" for l in lignes)
    assert any(l[4] == "4501" and l[6] == "CP01" and l[7] for l in lignes)    # compte auxiliaire et nom
    assert all(l[15] == "20280315" for l in lignes)                           # validées à l'approbation
    bal = list(csv.reader(io.StringIO(z.read("balance_2027.csv").decode("utf-8-sig")), delimiter=";"))
    assert bal[-1][1] == "Total" and bal[-1][2] == bal[-1][3]
    gl = z.read("grand_livre_2027.csv").decode("utf-8-sig")
    assert "4501.CP08" in gl
    lis = z.read("LISEZMOI.txt").decode()
    assert "CLOS" in lis and "15/03/2028" in lis and "À RÉGLER" in lis      # le compte d'attente non soldé est dit


def test_export_sans_cloture_ni_annexes(tmp_path):
    E, ops, st = _journal(tmp_path)
    z = zipfile.ZipFile(io.BytesIO(export_compta.archive(FICHE, E, 2027, "2027-01-01", "2027-12-31", [], None, None)))
    assert "annexes_2027.pdf" not in z.namelist()
    assert "NON CLOS" in z.read("LISEZMOI.txt").decode()
