#!/usr/bin/env bash
# Recrée la copropriété fictive de la démonstration. Lancé chaque nuit par mitoyen-demo-raz.timer.
#   À la main :  sudo bash /opt/mitoyen/deploiement/demo-remise-a-zero.sh
set -euo pipefail
cible=/var/lib/mitoyen-demo
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# 1. Préparer les nouvelles données à l'écart, sans toucher à la démo en service
PYTHONDONTWRITEBYTECODE=1 /opt/mitoyen/.venv/bin/python /opt/mitoyen/scripts/demo_interface.py "$tmp/demo" >/dev/null

# 2. Remplacer les données, service arrêté (quelques secondes)
systemctl stop mitoyen-demo 2>/dev/null || true
for d in data out; do
  find "$cible/$d" -mindepth 1 -delete
  cp -a "$tmp/demo/$d/." "$cible/$d/"
done
chown -R mitoyen-demo:mitoyen-demo "$cible"
systemctl start mitoyen-demo
echo "Démo remise à zéro : $(date '+%d/%m/%Y %H:%M')"
