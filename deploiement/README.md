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
| État des deux services | `systemctl status mitoyen caddy --no-pager` |

Les messages d'erreur peuvent contenir l'adresse du serveur ou des chemins : les relire avant de les partager.
