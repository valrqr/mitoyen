"""
export_compta.py — Étape 5 de la comptabilité : l'export d'un exercice.

Une archive ZIP, lisible sans Mitoyen, pour le successeur, un expert-comptable, un
copropriétaire qui vérifie les comptes, ou l'archivage (les documents comptables se
conservent au moins dix ans) :

| Fichier | Contenu |
|---|---|
| journal_<N>.txt | Toutes les écritures, au format du fichier des écritures comptables (FEC) : 18 colonnes séparées par des tabulations, dates AAAAMMJJ, montants à virgule. Un syndicat n'est pas tenu de produire un FEC ; le format est celui que tout logiciel comptable sait relire |
| balance_<N>.csv | Balance de l'exercice (mouvements de la période et soldes à la clôture), pour un tableur |
| grand_livre_<N>.csv | Les mouvements de chaque compte, avec le solde progressif |
| annexes_<N>.pdf | Les cinq annexes, si elles sont calculables |
| LISEZMOI.txt | Ce que contient l'archive, l'état des contrôles et de la clôture |

Les CSV sont en UTF-8 avec BOM, séparés par des points-virgules, pour s'ouvrir tels quels
dans un tableur français.
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import date
from decimal import Decimal

from compta import ZERO, balance, libelle_compte

JOURNAUX = {"ouverture": ("AN", "À-nouveaux et soldes d'ouverture"), "appel": ("AP", "Appels de fonds"),
            "ajustement": ("OD", "Opérations diverses (ajustements)"), "facture": ("AC", "Achats (factures)"),
            "banque": ("BQ", "Banque"), "attente": ("BQ", "Banque"), "cloture": ("CL", "Clôture et répartition")}

COLONNES_FEC = ["JournalCode", "JournalLib", "EcritureNum", "EcritureDate", "CompteNum", "CompteLib", "CompAuxNum",
                "CompAuxLib", "PieceRef", "PieceDate", "EcritureLib", "Debit", "Credit", "EcritureLet", "DateLet",
                "ValidDate", "Montantdevise", "Idevise"]


def _m(x: Decimal) -> str:
    return f"{Decimal(x):.2f}".replace(".", ",")


def _jjmmaaaa(iso: str) -> str:
    return iso.replace("-", "")


def _csv(lignes: list[list]) -> bytes:
    f = io.StringIO()
    w = csv.writer(f, delimiter=";", lineterminator="\r\n")
    for l in lignes:
        w.writerow(l)
    return ("\ufeff" + f.getvalue()).encode("utf-8")


def journal_fec(E: list[dict], du: str, au: str, noms: dict[str, str], valide_le: str | None) -> bytes:
    """noms : identifiant de compte auxiliaire -> libellé (CP03 -> nom du copropriétaire)."""
    f = io.StringIO()
    f.write("\t".join(COLONNES_FEC) + "\r\n")
    num = 0
    for e in E:
        if not (du <= e["date"] <= au):
            continue
        num += 1
        code, lib = JOURNAUX.get(e["source"], ("OD", "Opérations diverses"))
        for l in e["lignes"]:
            racine, _, aux = l["compte"].partition(".")
            valeurs = [code, lib, f"{num:06d}", _jjmmaaaa(e["date"]), racine, libelle_compte(racine), aux,
                       noms.get(aux, aux.replace("-", " ").title()) if aux else "", e["piece"], _jjmmaaaa(e["date"]),
                       e["libelle"], _m(l["debit"]), _m(l["credit"]), "", "",
                       _jjmmaaaa(valide_le) if valide_le else "", "", ""]
            f.write("\t".join(str(v).replace("\t", " ").replace("\n", " ") for v in valeurs) + "\r\n")
    return f.getvalue().encode("utf-8")


def balance_csv(E: list[dict], du: str, au: str, noms: dict[str, str]) -> bytes:
    mouv = balance(E, du, au)
    soldes = balance([e for e in E if e["date"] <= au])
    lignes = [["Compte", "Libellé", "Débits de l'exercice", "Crédits de l'exercice", "Solde débiteur à la clôture",
               "Solde créditeur à la clôture"]]
    for c in sorted(set(mouv) | set(soldes)):
        s = soldes.get(c, {"solde": ZERO})["solde"]
        m = mouv.get(c, {"debit": ZERO, "credit": ZERO})
        if not (m["debit"] or m["credit"] or s):
            continue
        aux = c.partition(".")[2]
        lib = libelle_compte(c.partition(".")[0]) + (f" — {noms.get(aux, aux)}" if aux else "")
        lignes.append([c, lib, _m(m["debit"]), _m(m["credit"]), _m(s) if s > 0 else "", _m(-s) if s < 0 else ""])
    td = sum((v["debit"] for v in mouv.values()), ZERO)
    tc = sum((v["credit"] for v in mouv.values()), ZERO)
    lignes.append(["", "Total", _m(td), _m(tc), "", ""])
    return _csv(lignes)


def grand_livre_csv(E: list[dict], du: str, au: str, noms: dict[str, str]) -> bytes:
    lignes = [["Compte", "Libellé du compte", "Date", "Pièce", "Libellé", "Débit", "Crédit", "Solde"]]
    comptes = sorted({l["compte"] for e in E if e["date"] <= au for l in e["lignes"]})
    for c in comptes:
        solde = ZERO
        aux = c.partition(".")[2]
        lib = libelle_compte(c.partition(".")[0]) + (f" — {noms.get(aux, aux)}" if aux else "")
        report = sum((l["debit"] - l["credit"] for e in E if e["date"] < du for l in e["lignes"] if l["compte"] == c), ZERO)
        if report:
            solde = report
            lignes.append([c, lib, du, "", "Report au début de l'exercice", "", "", _m(solde)])
        for e in E:
            if not (du <= e["date"] <= au):
                continue
            for l in e["lignes"]:
                if l["compte"] == c:
                    solde += l["debit"] - l["credit"]
                    lignes.append([c, lib, e["date"], e["piece"], e["libelle"], _m(l["debit"]), _m(l["credit"]), _m(solde)])
    return _csv(lignes)


def lisezmoi(copro_nom: str, exercice: int, du: str, au: str, controles: list[dict], cloture: dict | None,
             avec_annexes: bool, genere_le: date) -> bytes:
    def fr(iso):
        return date.fromisoformat(iso).strftime("%d/%m/%Y")
    lignes = [f"{copro_nom} — comptes de l'exercice {exercice} (du {fr(du)} au {fr(au)})",
              f"Archive préparée par Mitoyen le {genere_le:%d/%m/%Y}.", "",
              "État de l'exercice :",
              (f"  CLOS : comptes approuvés en assemblée générale le {fr(cloture['approuve_le'])}, clôture enregistrée le "
               f"{fr(cloture['cloture_le'])}. L'écriture CL{exercice} répartit les charges de l'exercice entre les "
               "copropriétaires." if cloture else
               "  NON CLOS : les comptes n'ont pas encore été approuvés, ou la clôture n'a pas été enregistrée. "
               "Les chiffres peuvent encore changer."), "",
              "Contrôles :"]
    lignes += [f"  [{'OK' if c['ok'] else 'À RÉGLER'}] {c['controle']} ({c['detail']})" for c in controles]
    lignes += ["", "Fichiers :",
               f"  journal_{exercice}.txt     toutes les écritures, au format FEC (tabulations, dates AAAAMMJJ)",
               f"  balance_{exercice}.csv     mouvements de l'exercice et soldes à la clôture (tableur, points-virgules)",
               f"  grand_livre_{exercice}.csv mouvements de chaque compte, avec le report et le solde progressif"]
    if avec_annexes:
        lignes.append(f"  annexes_{exercice}.pdf     les cinq annexes comptables (décret du 14 mars 2005)")
    lignes += ["", "Les comptes 4501.CPxx sont les comptes individuels des copropriétaires ; 401.xxx ceux des "
               "fournisseurs ; 471 le compte d'attente (opérations à justifier).",
               "Plan comptable : décret n° 2005-240 et arrêté du 14 mars 2005. Conservez cette archive au moins dix ans.",
               "Document d'aide à la gestion, pas un conseil comptable."]
    return ("\r\n".join(lignes) + "\r\n").encode("utf-8")


def archive(fiche: dict, E: list[dict], exercice: int, du: str, au: str, controles: list[dict],
            cloture: dict | None, annexes_pdf: bytes | None, genere_le: date | None = None) -> bytes:
    noms = {c["id"]: c.get("nom", c["id"]) for c in fiche.get("coproprietaires", [])}
    jour = genere_le or date.today()
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"journal_{exercice}.txt", journal_fec(E, du, au, noms, cloture["approuve_le"] if cloture else None))
        z.writestr(f"balance_{exercice}.csv", balance_csv(E, du, au, noms))
        z.writestr(f"grand_livre_{exercice}.csv", grand_livre_csv(E, du, au, noms))
        if annexes_pdf:
            z.writestr(f"annexes_{exercice}.pdf", annexes_pdf)
        z.writestr("LISEZMOI.txt", lisezmoi(fiche["copropriete"]["nom"], exercice, du, au, controles, cloture,
                                           bool(annexes_pdf), jour))
    return tampon.getvalue()
