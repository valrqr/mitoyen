# Installer Mitoyen sur un serveur

Notice pour un VPS sous Ubuntu (testée pour Ubuntu 26.04), déjà sécurisé : connexion par clé SSH seulement, pare-feu ouvert sur SSH, 80 et 443, mises à jour de sécurité automatiques. Le nom de domaine (ici `app.mitoyen.app`) pointe déjà vers le serveur (entrées DNS A et AAAA).

L'organisation, en deux pièces :

```
Internet ──HTTPS──▶ Caddy (ports 80 et 443, certificat automatique)
                        │
                        ▼  127.0.0.1:8000, invisible de l'extérieur
                    Mitoyen (service système, utilisateur « mitoyen » sans droits)
```

| Où | Quoi | Qui peut écrire |
|---|---|---|
| `/opt/mitoyen` | Le code, copie du dépôt public, et son environnement Python | root (mises à jour) |
| `/etc/mitoyen/mitoyen.env` | Les réglages et les secrets | root ; lisible par le service seulement |
| `/var/lib/mitoyen/data` et `out` | Les données des copros et les documents générés | le service |
| `/etc/caddy/Caddyfile` | L'accueil HTTPS | root |

Chaque bloc de commandes se tape sur le serveur (`ssh mitoyen`), dans l'ordre, **une ligne à la fois** : `sudo` avale les lignes collées pendant qu'il demande le mot de passe (`sudo -v` d'abord pour le lui donner à l'avance). Rien ne doit être recopié dans une conversation, un ticket ou une capture : surtout pas le contenu de `/etc/mitoyen/mitoyen.env`.

## 1. Les paquets

```bash
sudo apt update
sudo apt install -y git python3-venv caddy curl
```

Caddy démarre aussitôt avec une page d'exemple : on la remplace à l'étape 6.

## 2. L'utilisateur et les dossiers du service

```bash
sudo adduser --system --group --no-create-home --home /var/lib/mitoyen mitoyen
sudo install -d -o mitoyen -g mitoyen -m 750 /var/lib/mitoyen /var/lib/mitoyen/data /var/lib/mitoyen/out
```

## 3. Le code

```bash
sudo git clone https://github.com/valrqr/mitoyen.git /opt/mitoyen
sudo python3 -m venv /opt/mitoyen/.venv
sudo /opt/mitoyen/.venv/bin/pip install -r /opt/mitoyen/moteur/requirements.txt
```

## 4. Les données fictives

La copropriété fictive « Les Mimosas », avec des paiements à confirmer et des relances à préparer au 20 mai 2027 :

```bash
cd /opt/mitoyen
sudo .venv/bin/python scripts/demo_interface.py
sudo cp -a demo/data/. /var/lib/mitoyen/data/
sudo cp -a demo/out/. /var/lib/mitoyen/out/
sudo chown -R mitoyen:mitoyen /var/lib/mitoyen
sudo rm -rf demo
```

Aucune vraie donnée de copropriété sur ce serveur tant que la sauvegarde chiffrée hors du serveur n'est pas en place.

## 5. Les réglages et les secrets

On copie le modèle, puis Python remplit les trois secrets avec des valeurs aléatoires, sans les afficher :

```bash
sudo install -d -o root -g mitoyen -m 750 /etc/mitoyen
sudo install -o root -g mitoyen -m 640 /opt/mitoyen/deploiement/mitoyen.env.exemple /etc/mitoyen/mitoyen.env
sudo python3 - <<'PY'
import re, secrets
f = "/etc/mitoyen/mitoyen.env"
s = open(f).read()
for cle in ("MOTEUR_TOKEN", "INTERFACE_MOT_DE_PASSE", "INTERFACE_SECRET"):
    s = re.sub(rf"^{cle}=$", f"{cle}={secrets.token_urlsafe(32)}", s, flags=re.M)
open(f, "w").write(s)
print("Secrets générés.")
PY
```

Le mot de passe de l'interface est le seul à connaître. Pour le lire, une seule fois, puis le ranger dans le gestionnaire de mots de passe :

```bash
sudo grep '^INTERFACE_MOT_DE_PASSE=' /etc/mitoyen/mitoyen.env
```

Pour le changer plus tard : `sudo nano /etc/mitoyen/mitoyen.env`, puis `sudo systemctl restart mitoyen`.

## 6. Le service et l'accueil HTTPS

```bash
sudo cp /opt/mitoyen/deploiement/mitoyen.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mitoyen
curl -s http://127.0.0.1:8000/sante; echo
```

La dernière commande doit répondre `{"statut":"ok"}`. Puis Caddy :

```bash
sudo cp /opt/mitoyen/deploiement/Caddyfile /etc/caddy/Caddyfile
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

`validate` doit finir par « Valid configuration ». Au premier accès, Caddy obtient le certificat auprès de Let's Encrypt : compter quelques secondes. Il le renouvelle seul ensuite.

## 7. Vérifier

Depuis l'ordinateur, pas depuis le serveur :

- https://app.mitoyen.app/app/mimosas?au=2027-05-20 : la page de connexion, avec le cadenas dans la barre d'adresse ;
- http://app.mitoyen.app : redirigé vers https ;
- https://app.mitoyen.app/docs : « page introuvable », c'est voulu.

```bash
curl -sI https://app.mitoyen.app/app | grep -iE '^(HTTP|strict-transport|x-robots)'
```

## La démonstration (demo.mitoyen.app)

Une deuxième instance, sur le même serveur, avec le même code : la copropriété fictive des Mimosas, remise à zéro chaque nuit à 3 h 30 UTC (4 h 30 à Nice en hiver). Elle tourne sous son propre utilisateur (`mitoyen-demo`), avec ses propres données (`/var/lib/mitoyen-demo`) et ses propres réglages (`/etc/mitoyen/demo.env`) : rien ne la relie aux données de l'application. En mode démonstration (`moteur/demo.py`), un bandeau le rappelle sur chaque page, la date est fixée au 20 mai 2027, le dépôt de fichiers et la création de liens publics sont refusés, et chaque connexion est limitée à 60 formulaires par tranche de 10 minutes.

Deux états, réglés par `MITOYEN_DEMO_OUVERTE` :

| Valeur | État | Accès |
|---|---|---|
| `0` | Essais privés | Le mot de passe de la démo, donné aux testeurs |
| `1` | Ouverte à tous | Un bouton « Entrer dans la démo », sans mot de passe |

Avant de commencer : entrées DNS A et AAAA pour `demo` (même adresse que `app`), et `dig demo.mitoyen.app +short` qui répond.

### 1. Le code à jour, l'utilisateur et les dossiers

```bash
sudo bash /opt/mitoyen/deploiement/mettre-a-jour.sh
```

```bash
sudo adduser --system --group --no-create-home --home /var/lib/mitoyen-demo mitoyen-demo
```

```bash
sudo install -d -o mitoyen-demo -g mitoyen-demo -m 750 /var/lib/mitoyen-demo /var/lib/mitoyen-demo/data /var/lib/mitoyen-demo/out
```

### 2. Les réglages et les secrets

```bash
sudo install -o root -g mitoyen-demo -m 640 /opt/mitoyen/deploiement/demo.env.exemple /etc/mitoyen/demo.env
```

```bash
sudo python3 - <<'PY'
import re, secrets
f = "/etc/mitoyen/demo.env"
s = open(f).read()
for cle, n in (("MOTEUR_TOKEN", 32), ("INTERFACE_MOT_DE_PASSE", 9), ("INTERFACE_SECRET", 32)):
    s = re.sub(rf"^{cle}=$", f"{cle}={secrets.token_urlsafe(n)}", s, flags=re.M)
open(f, "w").write(s)
print("Secrets générés.")
PY
```

Le mot de passe des essais privés, plus court, est fait pour être donné aux testeurs :

```bash
sudo grep '^INTERFACE_MOT_DE_PASSE=' /etc/mitoyen/demo.env
```

C'est systemd, avec les droits de root, qui lit ces réglages au démarrage du service : le dossier `/etc/mitoyen` reste fermé aux deux utilisateurs des services.

### 3. Les services, les données et le minuteur

```bash
sudo cp /opt/mitoyen/deploiement/mitoyen-demo.service /opt/mitoyen/deploiement/mitoyen-demo-raz.service /opt/mitoyen/deploiement/mitoyen-demo-raz.timer /etc/systemd/system/
```

```bash
sudo systemctl daemon-reload
```

```bash
sudo systemctl enable mitoyen-demo
```

```bash
sudo bash /opt/mitoyen/deploiement/demo-remise-a-zero.sh
```

Il répond « Démo remise à zéro : … » et démarre la démo. Puis le minuteur de chaque nuit :

```bash
sudo systemctl enable --now mitoyen-demo-raz.timer
```

```bash
curl -s http://127.0.0.1:8001/sante; echo
```

### 4. L'accueil HTTPS

```bash
sudo cp /opt/mitoyen/deploiement/Caddyfile /etc/caddy/Caddyfile
```

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
```

```bash
sudo systemctl reload caddy
```

Vérifier depuis l'ordinateur : https://demo.mitoyen.app affiche la page de connexion avec le bandeau « Démonstration ». https://app.mitoyen.app doit toujours fonctionner.

### Ouvrir la démo à tous (le 14 décembre)

```bash
sudo sed -i 's/^MITOYEN_DEMO_OUVERTE=0$/MITOYEN_DEMO_OUVERTE=1/' /etc/mitoyen/demo.env
```

```bash
sudo systemctl restart mitoyen-demo
```

Pour la refermer : la même commande avec `1` et `0` inversés.

## La sauvegarde (hors du serveur)

Chaque nuit, `sauvegarde.sh` copie `/var/lib/mitoyen` (données et documents) et `/etc/mitoyen` (réglages) dans un coffre **restic**, chiffré sur le serveur avant l'envoi, sur un stockage européen distinct de l'hébergeur (ici une Storage Box Hetzner, accès SFTP sur le port 23). La démo, fictive, n'est pas sauvegardée.

Les heures du serveur sont en UTC : 2 h UTC = 3 h à Nice en hiver.

Deux secrets restent sur le serveur, dans `/etc/mitoyen-sauvegarde` (droits 700, root) : la clé SSH dédiée `cle_ssh` et la clé de chiffrement `cle_restic`. **Une copie de `cle_restic` doit être rangée hors du serveur** (gestionnaire de mots de passe) : sans elle, les sauvegardes sont illisibles. Ni l'une ni l'autre n'apparaît dans ce dépôt ou dans une conversation.

### 1. Les clés et l'accès au stockage

```bash
sudo apt install -y restic
```

```bash
sudo install -d -m 700 /etc/mitoyen-sauvegarde
```

```bash
sudo ssh-keygen -t ed25519 -N "" -f /etc/mitoyen-sauvegarde/cle_ssh -C sauvegarde-mitoyen
```

Ajouter le contenu de `/etc/mitoyen-sauvegarde/cle_ssh.pub` (la clé **publique**) aux clés SSH du stockage, avec l'accès SSH et l'accès externe activés. Puis déclarer l'hôte `sauvegarde` (remplacer `u123456` par l'identifiant du stockage) :

```bash
sudo install -d -m 700 /root/.ssh
```

```bash
sudo sh -c 'printf "Host sauvegarde\n  HostName u123456.your-storagebox.de\n  User u123456\n  Port 23\n  IdentityFile /etc/mitoyen-sauvegarde/cle_ssh\n  IdentitiesOnly yes\n" >> /root/.ssh/config'
```

```bash
sudo sftp sauvegarde
```

Accepter l'empreinte (`yes`), puis `ls` et `bye`.

### 2. La clé de chiffrement et le coffre

```bash
sudo sh -c 'umask 077; openssl rand -base64 32 > /etc/mitoyen-sauvegarde/cle_restic'
```

La recopier dans le gestionnaire de mots de passe (`sudo cat /etc/mitoyen-sauvegarde/cle_restic`, puis effacer l'écran).

```bash
sudo restic -r sftp:sauvegarde:mitoyen --password-file /etc/mitoyen-sauvegarde/cle_restic init
```

### 3. Le minuteur

```bash
sudo cp /opt/mitoyen/deploiement/mitoyen-sauvegarde.service /opt/mitoyen/deploiement/mitoyen-sauvegarde.timer /etc/systemd/system/
```

```bash
sudo systemctl daemon-reload
```

```bash
sudo systemctl start mitoyen-sauvegarde
```

```bash
sudo systemctl enable --now mitoyen-sauvegarde.timer
```

Conservation : 7 sauvegardes quotidiennes, 4 hebdomadaires, 12 mensuelles. Contrôle du coffre chaque nuit, relecture d'un dixième des données le dimanche. Côté stockage, des instantanés automatiques quotidiens (4 h UTC) protègent les copies même si le serveur était compromis.

### 4. Tester une restauration

Une sauvegarde n'en est une qu'une fois restaurée. Restaurer dans un dossier à part, puis comparer :

```bash
sudo restic -r sftp:sauvegarde:mitoyen --password-file /etc/mitoyen-sauvegarde/cle_restic restore latest --target /tmp/essai-restauration
```

```bash
sudo diff -r /var/lib/mitoyen /tmp/essai-restauration/var/lib/mitoyen && echo "Restauration identique"
```

```bash
sudo rm -rf /tmp/essai-restauration
```

À refaire une fois par trimestre.

## Mettre à jour

Après chaque `git push` sur le dépôt public :

```bash
sudo bash /opt/mitoyen/deploiement/mettre-a-jour.sh
```

Le script récupère le code, met à jour les bibliothèques, redémarre le service et vérifie qu'il répond.

## En cas de souci

| Symptôme | Commande |
|---|---|
| `ensurepip is not available` en créant l'environnement Python | `sudo apt install -y python3.14-venv` (le numéro suit la version de Python du serveur, `python3 --version`), puis `sudo rm -rf /opt/mitoyen/.venv` et recommencer l'étape 3 |
| L'interface ne répond pas | `sudo journalctl -u mitoyen -n 50 --no-pager` |
| Pas de HTTPS, erreur de certificat | `sudo journalctl -u caddy -n 50 --no-pager` (le DNS pointe-t-il bien vers le serveur ? `dig app.mitoyen.app +short`) |
| État des services | `systemctl status mitoyen mitoyen-demo caddy --no-pager` |
| Dernières remises à zéro de la démo | `systemctl list-timers mitoyen-demo-raz.timer` et `sudo journalctl -u mitoyen-demo-raz -n 20 --no-pager` |
| Dernières sauvegardes | `systemctl list-timers mitoyen-sauvegarde.timer` et `sudo journalctl -u mitoyen-sauvegarde -n 30 --no-pager` |
| Liste des sauvegardes dans le coffre | `sudo restic -r sftp:sauvegarde:mitoyen --password-file /etc/mitoyen-sauvegarde/cle_restic snapshots` |
| `unknown terminal type` ou « terminal is not fully functional » (terminal Ghostty) | depuis l'ordinateur : `infocmp -x xterm-ghostty \| ssh mitoyen -- tic -x -` |

Les messages d'erreur peuvent contenir l'adresse du serveur ou des chemins : les relire avant de les partager.
