#!/usr/bin/env bash
# Sauvegarde chiffrée (restic) des données de Mitoyen vers un stockage hors du serveur.
# Lancé chaque nuit par mitoyen-sauvegarde.timer.
#   À la main :  sudo bash /opt/mitoyen/deploiement/sauvegarde.sh
# Prérequis (voir README, « La sauvegarde ») : /etc/mitoyen-sauvegarde/cle_ssh, cle_restic,
# et l'hôte « sauvegarde » déclaré dans /root/.ssh/config. Aucun secret dans ce fichier.
set -euo pipefail
export RESTIC_REPOSITORY="${RESTIC_REPOSITORY:-sftp:sauvegarde:mitoyen}"
export RESTIC_PASSWORD_FILE="${RESTIC_PASSWORD_FILE:-/etc/mitoyen-sauvegarde/cle_restic}"

# 1. Sauvegarder les données et la configuration (la démo, fictive, n'est pas sauvegardée)
restic backup /var/lib/mitoyen /etc/mitoyen --tag nuit

# 2. Conserver 7 jours, 4 semaines, 12 mois ; supprimer le reste
restic forget --tag nuit --keep-daily 7 --keep-weekly 4 --keep-monthly 12 --prune

# 3. Contrôler le coffre : la structure chaque nuit, un dixième des données relu le dimanche
if [ "$(date +%u)" = 7 ]; then
  restic check --read-data-subset=10%
else
  restic check
fi
echo "Sauvegarde terminée : $(date '+%d/%m/%Y %H:%M') UTC"
