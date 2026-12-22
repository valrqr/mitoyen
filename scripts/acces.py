"""
acces.py — Gérer les comptes de l'offre hébergée (connexion par code e-mail), sur le serveur.

    sudo -u mitoyen MOTEUR_DATA_DIR=/var/lib/mitoyen/data /opt/mitoyen/.venv/bin/python \\
        /opt/mitoyen/scripts/acces.py ajouter adresse@exemple.fr mimosas syndic --nom "Prénom Nom"
    … acces.py retirer adresse@exemple.fr mimosas       (une copropriété)
    … acces.py retirer adresse@exemple.fr               (tout le compte)
    … acces.py lister

Rôles : syndic, suppleant, conseil.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "core"))
import acces  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description="Comptes de l'offre hébergée de Mitoyen")
    s = p.add_subparsers(dest="action", required=True)
    a = s.add_parser("ajouter")
    a.add_argument("adresse"); a.add_argument("copro"); a.add_argument("role", choices=sorted(acces.ROLES))
    a.add_argument("--nom")
    r = s.add_parser("retirer")
    r.add_argument("adresse"); r.add_argument("copro", nargs="?")
    s.add_parser("lister")
    args = p.parse_args()
    donnees = Path(os.getenv("MOTEUR_DATA_DIR", RACINE / "data"))
    config = Path(os.getenv("MOTEUR_CONFIG_DIR", RACINE / "config"))
    if args.action == "ajouter":
        if not (config / f"{args.copro}.yaml").is_file():
            print(f"Copropriété inconnue : {args.copro} (pas de {config / args.copro}.yaml)", file=sys.stderr)
            return 1
        acces.donner_acces(donnees, args.adresse, args.copro, args.role, args.nom)
        print(f"Accès donné : {acces.normaliser(args.adresse)} → {args.copro} ({acces.ROLES[args.role]})")
    elif args.action == "retirer":
        acces.retirer_acces(donnees, args.adresse, args.copro)
        print("Accès retiré.")
    else:
        for adresse, c in sorted(acces.comptes(donnees).items()):
            roles = ", ".join(f"{k} ({acces.ROLES[v]})" for k, v in sorted(c["copros"].items()))
            print(f"{adresse}{' — ' + c['nom'] if c.get('nom') else ''} : {roles}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
