#!/usr/bin/env bash
# Met Mitoyen à jour sur le serveur depuis le dépôt public, puis redémarre le service.
#   sudo bash /opt/mitoyen/deploiement/mettre-a-jour.sh
set -euo pipefail
cd /opt/mitoyen
avant=$(git rev-parse --short HEAD)
git pull --ff-only --quiet
.venv/bin/pip install --quiet -r moteur/requirements.txt
systemctl restart mitoyen
for _ in 1 2 3 4 5 6 7 8 9 10; do
  if curl -fsS http://127.0.0.1:8000/sante >/dev/null 2>&1; then
    echo "Mitoyen à jour : $avant → $(git rev-parse --short HEAD)"
    exit 0
  fi
  sleep 1
done
echo "Le service ne répond pas : sudo journalctl -u mitoyen -n 50 --no-pager" >&2
exit 1
