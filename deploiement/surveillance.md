# Surveiller les sites de Mitoyen (Uptime Kuma)

Décidé le 18/12/2026 après une panne de la vitrine remarquée par hasard. Uptime Kuma, logiciel libre, tourne sur le VPS et prévient par e-mail quand un site ne répond plus, quand un certificat HTTPS approche de son expiration, ou quand une page ne contient plus le texte attendu.

**Limite à connaître** : installé sur le VPS, il surveille bien la vitrine (hébergée chez statichost.eu), mais il ne peut pas signaler une panne du VPS lui-même. Voir « Plus tard » en fin de notice.

Comme pour le reste du serveur : chaque commande se tape **une ligne à la fois**, `sudo -v` d'abord. Aucun mot de passe, aucun jeton dans ce fichier ni dans une conversation.

## 1. Node.js

Uptime Kuma demande Node.js 20.4 ou plus récent.

```bash
sudo -v
sudo apt update
sudo apt install -y nodejs npm git
node -v
```

Si `node -v` affiche une version inférieure à 20.4, s'arrêter et demander de l'aide avant de continuer.

## 2. Utilisateur et dossiers

```bash
sudo adduser --system --group --home /var/lib/uptime-kuma kuma
sudo install -d -o kuma -g kuma -m 750 /var/lib/uptime-kuma/data
sudo install -d -o kuma -g kuma -m 755 /opt/uptime-kuma
```

## 3. Installation

Le script `setup` se place lui-même sur la dernière version publiée (pas la branche de développement) et télécharge l'interface déjà construite.

```bash
sudo -u kuma -H git clone https://github.com/louislam/uptime-kuma.git /opt/uptime-kuma
sudo -u kuma -H bash -c 'cd /opt/uptime-kuma && npm run setup'
```

## 4. Le service

Le fichier `uptime-kuma.service` est rangé dans ce dépôt, dans `deploiement/`. Le serveur en garde une copie dans `/opt/mitoyen`, mais cette copie ne se met à jour que quand on lance la mise à jour de Mitoyen. Donc, avant la commande `cp` ci-dessous :

1. sur le Mac, le commit qui contient `uptime-kuma.service` doit être poussé sur GitHub (`git push`) ;
2. sur le serveur, lancer la mise à jour habituelle, qui récupère ce commit :

```bash
sudo bash /opt/mitoyen/deploiement/mettre-a-jour.sh
ls /opt/mitoyen/deploiement/uptime-kuma.service
```

La seconde ligne doit afficher le chemin du fichier. Si elle répond « No such file or directory », le commit n'est pas encore sur GitHub. La mise à jour redémarre Mitoyen et la démo : quelques secondes d'interruption.

Ensuite, installer le service :

```bash
sudo cp /opt/mitoyen/deploiement/uptime-kuma.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now uptime-kuma
systemctl status uptime-kuma --no-pager
```

Vérifier qu'il n'écoute que sur la machine (la ligne doit montrer `127.0.0.1:3001`, jamais `0.0.0.0` ni `*`) :

```bash
sudo ss -ltnp | grep 3001
```

## 5. Ouvrir l'interface depuis le Mac (tunnel SSH)

Dans le Terminal **du Mac**, laisser tourner :

```bash
ssh -N -L 3001:127.0.0.1:3001 mitoyen
```

Puis ouvrir http://localhost:3001 dans le navigateur. À la première visite :
- créer le compte administrateur ; le mot de passe va dans le gestionnaire de mots de passe ;
- dans Paramètres > Sécurité, activer la double authentification.

Fermer le tunnel (Ctrl-C) une fois fini.

## 6. Les sondes

| Nom | Type | Adresse | Réglage |
|---|---|---|---|
| Vitrine | HTTP(s) - mot-clé | https://mitoyen.app | mot-clé : `Partagez les murs` |
| Application | HTTP(s) | https://app.mitoyen.app/app | code attendu 200-399 |
| Démo | HTTP(s) | https://demo.mitoyen.app | code attendu 200-399 |
| Outil de séance | HTTP(s) | https://mitoyen.app/seance/ | code attendu 200-399 |

Pour chacune : intervalle 5 minutes, 2 nouvelles tentatives avant d'alerter, **« Notification d'expiration du certificat » cochée** (alerte 14 et 7 jours avant).

## 7. Les alertes par e-mail

Paramètres > Notifications > Configurer une notification, type « Email (SMTP) », destinataire : admin@mitoyen.app.

Le serveur d'envoi : la messagerie Proton, si l'offre permet les envois SMTP (Paramètres de Proton > IMAP/SMTP > jetons SMTP, pour une adresse du domaine). Le jeton se génère dans Proton et se colle **directement** dans Uptime Kuma, jamais ailleurs. Envoyer une notification de test, puis l'activer « par défaut » pour toutes les sondes.

## 8. Mises à jour

Une fois par mois, avec la revue de sécurité :

```bash
sudo -u kuma -H bash -c 'cd /opt/uptime-kuma && git fetch --all && npm run setup'
sudo systemctl restart uptime-kuma
```

Les données (sondes, historique) sont dans `/var/lib/uptime-kuma`, qui n'est pas dans la sauvegarde restic : c'est voulu. Perdre l'historique n'est pas grave ; le tableau des sondes ci-dessus suffit pour tout refaire.

## Plus tard

Pour être prévenu d'une panne du VPS lui-même, il faut un regard extérieur : une seconde sonde hébergée ailleurs (par exemple une petite instance chez un autre hébergeur européen), ou un service de surveillance externe européen. À décider si le service payant démarre.
