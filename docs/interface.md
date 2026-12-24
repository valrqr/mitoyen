# L'interface du syndic

[← Retour à l'accueil](../README.md)

Le moteur sert aussi une interface web, à l'adresse `/app`. Pas d'application à installer : un navigateur suffit, sur ordinateur, tablette ou téléphone.

<p align="center"><img src="apercu_interface.png" alt="Tableau de bord" width="760"></p>

## Les écrans

| Écran | Ce qu'on y fait |
|---|---|
| **Tableau de bord** | La liste de ce qui est à faire, du plus urgent au moins pressé, rédigée en phrases : paiements à confirmer, relances à préparer, convocations à notifier, appel de fonds à préparer, contrats et diagnostics. À côté, trois chiffres : impayés, prochaine AG, fonds de travaux |
| **Impayés** | Importer le relevé bancaire ; rattacher un paiement ou l'écarter en un clic ; préparer une relance, l'ouvrir, la marquer envoyée |
| **Appels de fonds** | Les quatre trimestres de l'exercice : préparer le projet, relire le récapitulatif, valider les avis |
| **Assemblées générales** | Préparer une AG (l'ordre du jour habituel est proposé), voir son calendrier légal, ouvrir les formulaires de vote, la feuille de présence, le procès-verbal |
| **Travaux** | Un dossier par chantier : ajouter les devis (montant, validité, PDF), les voir dans leur ordre d'arrivée sans classement ni recommandation, la quote-part de chacun selon chaque devis, qui doit décider et selon quelle majorité, le comparatif à joindre à la convocation |
| **Plan de travaux** | Le financement des dix ans du plan en un graphique : la part payée par le fonds, la part à appeler en plus. Un simulateur recalcule tout quand on change la cotisation ou la hausse des prix. Pour chaque ligne : ouvrir le dossier de travaux, la reporter, la marquer réalisée |
| **Signalements** | Le lien de la copropriété et l'affiche du hall avec son QR code ; les signalements des voisins, urgents d'abord, avec description, photo et contact ; l'état et une note visible des voisins à mettre à jour ; le délai de déclaration à l'assurance pour les fuites et les dégradations |
| **Copropriétaires** | Présentés étage par étage, comme sur le tableau d'interphone du hall : lots, mail ou courrier, grands caractères, aidant, retard éventuel. Un clic sur un nom ouvre sa fiche : coordonnées, mail ou courrier (avec la trace de la demande de papier), grands caractères, proche aidant (avec la date de son accord écrit). « Enregistrer un changement de propriétaire » inscrit le nouveau propriétaire après une vente, une succession ou une donation |
| **Documents** | Affiche du hall, fiche synthétique, plan de travaux, règlement en clair (import, relecture, validation, lien de consultation), packs de bienvenue, dossier de vente, déclarations de meublés de tourisme, dossier de transfert vers un autre syndic |

<p align="center"><img src="apercu_interphone.png" alt="Les copropriétaires, comme sur le tableau d'interphone" width="760"></p>

<p align="center"><img src="apercu_plan_interface.png" alt="Le plan de travaux : financement année par année et simulateur de cotisation" width="760"></p>

## Créer une copropriété

L'assistant de mise en route (`/app/nouvelle`, lien « Ajouter une copropriété » ; un compte sans copropriété y arrive directement) remplace l'écriture à la main de `config/<copro>.yaml` :

| Étape | Ce qu'on saisit |
|---|---|
| Point de départ | Reprise d'un syndic sortant, départ sans transmission, ou copropriété nouvelle : la liste « ensuite » de la dernière étape en dépend |
| L'immeuble | Nom, adresse, numéro du registre national, période de construction, chauffage, bâtiments, début de l'exercice |
| Les lots | L'état descriptif de division : numéro, type, étage, tantièmes de chaque clé ; la somme est contrôlée contre la base de chaque clé |
| Les copropriétaires | Noms, adresses électroniques, mode d'envoi, grands caractères, puis le propriétaire de chaque lot |
| Le syndic | Le syndic bénévole, les dates du mandat (3 ans au plus), le conseil syndical, syndicat coopératif ou non |
| Budget et contrats | Le budget prévisionnel voté, le fonds de travaux (5 % au moins), les contrats en cours |
| Vérifier et créer | Les contrôles de la fiche complète, puis ce qu'il restera à faire dans Mitoyen |

Chaque étape est enregistrée dans un brouillon (`data/_mise_en_route/`) : on peut s'arrêter et reprendre. La fiche est écrite une seule fois, jamais par-dessus une fiche existante ; ensuite, tout passe par le journal décrit ci-dessous. Les coordonnées bancaires ne se saisissent pas dans l'assistant. Indisponible en mode démonstration.

## Modifier la fiche sans toucher au fichier

La fiche de la copropriété (`config/<copro>.yaml`) reste la base. Ce que le syndic modifie dans l'interface
(coordonnées d'un copropriétaire, nouveau propriétaire après une vente) est ajouté à un journal,
`data/<copro>/fiche_modifications.json`, rejoué à chaque lecture de la fiche :

- le fichier de configuration et ses commentaires ne sont jamais réécrits ;
- chaque modification est datée, avec son motif : c'est la trace du syndic bénévole ;
- chaque modification est contrôlée sur la fiche complète avant d'être enregistrée (adresse électronique
  valide, accord écrit pour un proche aidant, un seul vendeur par changement…) ; si la fiche devenait
  incohérente, rien n'est enregistré et un message dit pourquoi ;
- un ancien copropriétaire n'est jamais effacé : il garde ses comptes (et une éventuelle dette de vendeur),
  mais ne reçoit plus les envois de la copropriété ;
- le parcours de vente (Documents → Dossier de vente) mène directement au changement de propriétaire,
  lots et date de l'acte déjà remplis.

« Télécharger la fiche à jour » produit le YAML complet (sans les commentaires), pour l'archiver ou remplacer
le fichier de configuration. Les coordonnées bancaires et le prélèvement ne se modifient pas dans l'interface,
et aucun code d'accès n'est jamais demandé.

## Je pars en vacances

Le lien « Je pars en vacances », en bas du menu, ouvre l'écran d'absence. Le syndic reste seul syndic : la loi ne lui permet pas de se faire remplacer, et seule l'AG peut autoriser une délégation de pouvoir pour un objet précis (loi du 10 juillet 1965, art. 18, majorité de l'article 25 ; à vérifier sur Légifrance).

| Quand | Ce que fait Mitoyen |
|---|---|
| Avant le départ | Liste ce qui tombe entre aujourd'hui et la semaine du retour : appels de fonds à envoyer, convocations d'AG, contrats à résilier ou renouveler, diagnostics. Deux semaines avant le départ, le tableau de bord le rappelle |
| Pendant l'absence | La page de signalement annonce la date de retour et, si le relais l'a accepté, son numéro dans les urgences. L'accusé de réception dit que le signalement sera traité au retour |
| Pour le relais | Une page privée (lien noindex), ouverte de la veille du départ au dernier jour d'absence : signalements en cours, numéros d'astreinte, prestataires sous contrat. Ni comptes, ni nom des voisins qui signalent |
| À l'AG | Un projet de résolution qui délègue au relais les seules urgences, avec un plafond par intervention |

Au-delà de trois mois, Mitoyen refuse : ce n'est plus une absence, il faut désigner un nouveau syndic. « Je suis rentré » supprime l'absence et éteint le lien du relais.

## Obligations de l'immeuble

La rubrique « Obligations » liste ce que la loi impose à la copropriété, déduit de la fiche : registre des copropriétés, fiche synthétique, notification du procès-verbal, assurance, fonds de travaux (5 % du budget, ou 2,5 % du plan de travaux adopté si c'est plus), plan pluriannuel de travaux, DPE collectif, amiante, plomb des parties communes (immeubles d'avant 1949), ascenseur (contrat et contrôle tous les 5 ans), chauffage collectif (chaudière, individualisation des frais), carnet d'entretien.

- Chaque obligation dit si l'immeuble est concerné, pourquoi, son rythme et sa source. Quand la fiche ne permet pas de trancher (période de construction à cheval sur une date clé), c'est « à vérifier », jamais « non conforme ». Le champ facultatif `annee_permis_construire` de la fiche lève l'ambiguïté.
- Le syndic déclare « fait le… » ou « non concerné, parce que… ». Chaque déclaration est datée et conservée dans `data/<copro>/obligations.json` (journal jamais réécrit).
- Les retards et les échéances proches remontent dans l'échéancier et le tableau de bord (type `obligation`), sans doubler les alertes des diagnostics déjà présents dans la fiche.
- La notification du procès-verbal se compte depuis la dernière AG tenue dans Mitoyen, ou à défaut depuis la date de la fiche.
- Quand une obligation demande un vote (DPE collectif, projet de plan pluriannuel de travaux, individualisation des frais de chauffage), la page montre le projet de résolution et sa majorité ; il est ajouté à l'ordre du jour type proposé à la création d'une AG, avec le prestataire et le montant à compléter d'après les devis.
- Le bulletin de santé compte les obligations à jour (« 6 sur 11 à jour ») et détaille celles en retard, à faire ou à vérifier.

## Calendrier

Le tableau de bord montre le mois en cours sous les chiffres clés : un point sous chaque jour qui porte une date (orange quand elle est urgente, à une semaine ou moins), la liste des dates du mois, et des flèches pour passer au mois précédent ou suivant. Les dates viennent d'un seul endroit : assemblées et dernier jour pour notifier les convocations, appels de fonds de l'exercice, contrats, diagnostics, obligations et lignes du plan de travaux.

« Ajouter à mon agenda » ouvre la page `/app/<copro>/agenda` : les douze prochains mois, et un lien d'abonnement à coller une fois dans son agenda personnel (Google, Apple, Thunderbird, Outlook). L'agenda se met à jour tout seul, avec un rappel la veille des dates importantes. Le lien est désactivé par défaut ; il se coupe ou se renouvelle comme les autres liens publics (`data/<copro>/agenda.json`). Le récapitulatif par mail du lundi reste celui du workflow `echeancier_hebdo.json`.

## Convocations

Sur la page d'une AG, « Préparer toutes les convocations » produit d'un coup, pour chaque copropriétaire, un PDF complet : la lettre de convocation (date, lieu, ordre du jour avec les projets de résolution et leur majorité, comment voter sans venir, où consulter les justificatifs), « L'AG en bref », ce que chaque résolution lui coûterait, son formulaire de vote par correspondance, puis les pièces que l'ordre du jour impose de joindre (décret du 17 mars 1967, art. 11) : annexes comptables si l'AG approuve les comptes, projet de plan de travaux s'il est présenté, et **le devis visé par chaque résolution de travaux, joint automatiquement**. La lettre renvoie au numéro de chaque pièce.

Les convocations sont triées selon le canal de chacun : un lot postal à imprimer (recto-verso, page d'adresse) pour la lettre recommandée, un ZIP et la liste des adresses pour un service de lettre recommandée électronique ; un simple mail ne vaut pas convocation. Chaque envoi est inscrit au registre au statut « préparé ». Refaire les convocations remplace ce qui n'est pas encore parti. Les boutons par copropriétaire restent disponibles pour refaire un seul document.

## Icônes

Le menu, les liens du bas de la barre latérale, les marques de contrôle (conforme, point d'attention, information manquante) et les liens de retour portent des icônes Material Symbols de Google, sous licence Apache 2.0. Elles sont copiées dans `moteur/icones/` et intégrées en SVG dans les pages : rien n'est chargé depuis les serveurs de Google. Dans un gabarit : `{{ icone("folder") }}` ; la couleur suit le texte.

## Mode démonstration

Pour une instance publique de démonstration (demo.mitoyen.app), avec la copropriété fictive des Mimosas recréée chaque nuit par `scripts/demo_interface.py`. Réglages : `MITOYEN_DEMO=1` l'active ; `MITOYEN_DEMO_OUVERTE=1` remplace le mot de passe par un bouton « Entrer dans la démo » (à `0`, le mot de passe de l'interface sert aux essais privés) ; `MITOYEN_DEMO_AU` fixe la date du jour (20 mai 2027 par défaut).

- Un bandeau rappelle sur chaque page qu'il s'agit d'une démonstration.
- Le dépôt de fichiers et la création de liens publics sont refusés, avec une page qui explique à quoi sert la fonction dans une vraie copropriété.
- Chaque adresse IP est limitée à 60 formulaires par tranche de 10 minutes.
- Sans `MITOYEN_DEMO`, rien ne change.

Installation sur le serveur : [deploiement/README.md](../deploiement/README.md), section « La démonstration ».

## Aide

Le lien « Aide », en bas du menu, dit ce que couvre le support : le fonctionnement de l'outil (accès, documents qui ne se génèrent pas, anomalies), pas la gestion de la copropriété (impayés, litiges, travaux, règles de vote). Pour ces questions, il renvoie vers l'ADIL du département, gratuite, ou un professionnel : Mitoyen n'est ni syndic ni conseil juridique. Des exemples côte à côte montrent la différence entre « comment faire dans l'outil » et « que faire dans ma copro ».

## Plan de relève

Le lien « Plan de relève », en bas du menu, prépare la suite si le syndic devait s'arrêter du jour au lendemain. Il n'y a qu'un syndic, seul responsable ; la loi prévoit qui prend le relais (loi du 10 juillet 1965, à vérifier sur Légifrance) : en syndicat coopératif, un vice-président élu par le conseil syndical (art. 17-1) ; sinon, le président du conseil syndical, qui peut convoquer l'AG pour désigner un nouveau syndic (art. 18) ; sans conseil syndical, le tribunal.

| Élément | Ce que fait Mitoyen |
|---|---|
| Suppléants | Un ou deux copropriétaires actuels, jamais le syndic, avec leur rôle et la date de leur accord (obligatoire) |
| « Relève prête ? » | Sept points : accord, bon rôle selon le mode de gestion, conseil syndical, coordonnées, lien envoyé, mandat qui court encore, dossier vérifié depuis moins de six mois |
| Page du suppléant | Lien privé (noindex), désactivé par défaut, renouvelable : marche à suivre, projet de convocation, numéros d'astreinte |
| Dossier de passation | Le dossier de transfert (art. 18-2), fabriqué au moment du téléchargement, donc toujours à jour ; remis seulement à un suppléant membre du conseil syndical. Chaque téléchargement est noté et visible par le syndic |
| Projet de convocation | AG « désignation d'un nouveau syndic » signée par le président du conseil syndical, ou réunion du conseil syndical en coopératif ; date et lieu à compléter |

## Choix de conception

- **Deux polices, deux publics.** L'outil du syndic utilise Barlow, inspirée de la signalétique : fine, nette, en 16 px. La page de vote en ligne et les documents envoyés par courrier utilisent Atkinson Hyperlegible, dessinée pour les personnes malvoyantes. Les documents reçus par mail et les documents collectifs (affiches, PV, fiche synthétique) restent en Helvetica.
- **La charte des documents.** Le noir du logo, du blanc, un gris pierre ; l'orange est réservé aux chiffres importants, comme sur les PDF.
- **Rien d'externe.** Les polices et htmx (qui rend les boutons actifs sans recharger la page) sont servis par l'application elle-même : aucun appel à un service tiers.
- **Neutre sur les devis.** Les devis s'affichent dans leur ordre d'arrivée ; aucun n'est surligné, classé ni recommandé. La fourchette des prix et l'écart à l'estimation du plan sont donnés sans désigner d'entreprise : le choix revient au conseil syndical et à l'assemblée.
- **Le même principe que le moteur.** L'interface ne fait rien que le syndic n'ait demandé : elle prépare, il valide.

## Connexion et sécurité

| Réglage (`.env`) | Rôle |
|---|---|
| `INTERFACE_MOT_DE_PASSE` | Le mot de passe du syndic. Vide : `MOTEUR_TOKEN` sert de mot de passe |
| `INTERFACE_HTTPS` | `1` en production derrière HTTPS : le cookie de session n'est alors envoyé qu'en HTTPS |
| `INTERFACE_SUPPORT` | Facultatif : l'adresse du support technique affichée dans la page « Aide ». Vide (installation autonome) : l'aide renvoie vers le dépôt du projet |
| `INTERFACE_SECRET` | Facultatif : la clé qui signe les sessions (sinon dérivée de `MOTEUR_TOKEN`) |

Avec le mot de passe unique (auto-hébergement), la connexion ouvre une session signée de 8 heures. Elle donne accès aux mêmes routes que la clé d'API, ce qui permet d'ouvrir les PDF depuis l'interface. Le cookie est en `SameSite=Lax` : un formulaire posté depuis un autre site n'emporte pas la session.

### Offre hébergée : code par e-mail et appareils

Avec `MITOYEN_ACCES=code`, chaque personne a un compte (son adresse e-mail) et un rôle par copropriété : syndic, suppléant ou conseil syndical (`scripts/acces.py ajouter|retirer|lister`). Pas de mot de passe :

- un code à 6 chiffres est envoyé par e-mail (`SMTP_*`) : valable 10 minutes, à usage unique, conservé haché, 5 essais, 3 codes par quart d'heure ; la réponse est la même que l'adresse ait un compte ou non ;
- l'appareil reste ensuite connecté 30 jours. Il est enregistré côté serveur (une empreinte et un libellé comme « Firefox sur Mac », ni adresse IP ni navigateur complet) : la page **Mes appareils** permet d'en déconnecter un, ou tous d'un coup, avec effet immédiat, API comprise ;
- les copropriétés du compte sont relues à chaque requête : un accès retiré l'est aussitôt ;
- pour les exports complets (fiche, dossier de transfert, archive comptable), le code est redemandé s'il date de plus de 15 minutes.

| Réglage (`.env`) | Rôle |
|---|---|
| `MITOYEN_ACCES` | `code` pour l'offre hébergée ; vide pour le mot de passe unique |
| `SMTP_HOTE`, `SMTP_PORT`, `SMTP_UTILISATEUR`, `SMTP_MOT_DE_PASSE`, `SMTP_EXPEDITEUR` | L'envoi des e-mails (STARTTLS) |
| `ALERTE_ADRESSE`, `MITOYEN_INSTANCE` | Facultatif : un e-mail à chaque erreur serveur, sans donnée de copropriété (une même erreur au plus une fois par heure, 10 par heure en tout) |

## Modules complémentaires

Un module extérieur au moteur peut s'y brancher sans le modifier : `interface.ajouter_module(rubriques=…, taches=…, gabarits=…)` ajoute des rubriques à la barre latérale, des tâches à la liste « à faire » du tableau de bord et un dossier de gabarits ; un gabarit qui étend `base.html` peut charger ses styles dans le bloc `tete`. Ses routes s'ajoutent à l'application FastAPI (`app.include_router`).

## Essayer

```bash
python scripts/demo_interface.py
MOTEUR_DATA_DIR=demo/data MOTEUR_OUT_DIR=demo/out INTERFACE_MOT_DE_PASSE=demo uvicorn moteur.api:app --reload
```

Ouvrir http://localhost:8000/app/mimosas?au=2027-05-20, mot de passe `demo`. Le paramètre `au` fixe la date de la démonstration : au 20 mai 2027, des paiements attendent confirmation, des relances sont à préparer, les convocations de l'AG du 12 juin doivent partir, et le dossier de la porte de hall compte trois devis dont un expiré. Un lien dans la barre latérale ramène à la date du jour.

## Ce qui viendra

Les sondages du conseil syndical sur les devis restent pour l'instant accessibles par l'API. La tenue de séance d'AG sur tablette et le suivi de chantier feront partie d'une offre complémentaire.
