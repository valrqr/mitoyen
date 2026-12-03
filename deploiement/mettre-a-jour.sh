#!/usr/bin/env bash
# Met Mitoyen à jour sur le serveur depuis le dépôt public, puis redémarre le service.
#   sudo bash /opt/mitoyen/deploiement/mettre-a-jour.sh
set -euo pipefail
cd /opt/mitoyen
avant=$(git rev-parse --short HEAD)
git pull --ff-only --quiet
.venv/bin/pip install --quiet -r moteur/requirements.txt
# Redémarre l'application, et la démonstration si elle est installée, puis vérifie qu'elles répondent
verifier() {  # service port
  systemctl restart "$1"
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    curl -fsS "http://127.0.0.1:$2/sante" >/dev/null 2>&1 && return 0
    sleep 1
  done
  echo "$1 ne répond pas : sudo journalctl -u $1 -n 50 --no-pager" >&2
  return 1
}
verifier mitoyen 8000
if systemctl is-enabled --quiet mitoyen-demo 2>/dev/null; then verifier mitoyen-demo 8001; fi
echo "Mitoyen à jour : $avant → $(git rev-parse --short HEAD)"
