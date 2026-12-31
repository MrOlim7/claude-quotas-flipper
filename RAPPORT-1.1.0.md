# Rapport de la version 1.1.0

Ce rapport dit ce qui a changé et pourquoi, ce qui a été vérifié et comment, et ce qui ne l'a **pas** été. La procédure de mise à jour est dans [LISEZ-MOI.md](LISEZ-MOI.md#mise-à-jour-depuis-la-10), la liste courte dans [CHANGELOG.md](CHANGELOG.md).

## 1. La panne « Relay offline » avec une adresse IP

**Cause.** La Devboard utilise Mbed TLS 2.28.7. Sa fonction de vérification ne compare le serveur qu'aux entrées `DNS` du certificat et saute les entrées `IP`. La version 1.0 créait, pour une adresse, un certificat avec une entrée `IP` seule : correct pour un PC, toujours refusé par la carte. Le relais n'y était pour rien, et l'écran ne le disait pas.

**Reproduction.** De vrais échanges TLS avec Mbed TLS 2.28.7 compilé sur un ordinateur : même certificat, accepté par OpenSSL et refusé par Mbed TLS (`CN mismatch`).

**Correction, sans affaiblir TLS.** Deux corrections indépendantes, chacune suffisante :

1. Le firmware fait la comparaison manquante : les 4 octets de l'adresse demandée doivent être exactement ceux d'une entrée `IP` du certificat. Seule l'erreur de nom est alors levée. L'autorité, la signature, les dates et l'usage restent vérifiés par Mbed TLS (`relay_certificate.h`).
2. Les nouveaux certificats portent l'adresse sous les deux formes, ce qui suffit au firmware 1.0.

Les tests refusent un certificat d'une autre adresse, d'une autre autorité ou expiré. En retirant volontairement la comparaison, ou en levant toutes les erreurs, ces tests échouent bien.

## 2. Ce que renvoie vraiment Claude Code

Étudié avec le vrai Claude Code 2.1.358, un faux serveur local et un faux compte.

- `get_usage` contient `five_hour` et `seven_day`, puis les limites par modèle sous trois formes selon les versions : une liste `limits` qui nomme n'importe quel modèle, une liste `model_scoped`, et deux champs `seven_day_opus` / `seven_day_sonnet`. Le relais lit les trois, sans doublon, et n'envoie rien quand il n'y en a pas.
- Une limite sans valeur reste inconnue. Elle n'est jamais remplacée par zéro ou par une estimation.
- Une session expirée ressemble d'abord à une panne passagère. Le relais demande alors `claude auth status` et affiche « Connecte Claude » si la connexion est perdue.
- Quand Anthropic limite les requêtes, Claude Code peut renvoyer sa dernière mesure sans dire son âge. Le relais ne peut pas le détecter.

## 3. Changements par partie

**Application.** Pages, OK qui enchaîne restant, utilisé et temps, compte à rebours à la minute, pourcentages en gras, barres grisées pour les valeurs anciennes, « Inconnu » pour les valeurs absentes, icône d'état, messages DNS, certificat et « Pas un relais ». L'ancien pourcentage disparaît dès que l'heure de réinitialisation est passée.

**Protocole.** Des lignes `CL1 M` facultatives précèdent la mesure. L'application 1.0 les ignore. En Wi-Fi, le relais ne les envoie qu'aux cartes qui les demandent. Tous les mélanges de versions 1.0 et 1.1 fonctionnent.

**Devboard.** DNS, connexion, certificat et réponse sont des étapes séparées, chacune avec son erreur. Une tentative Wi-Fi bloquée est abandonnée avant la suivante. Plusieurs demandes reçues pendant une attente ont une seule réponse. Un test complet se lance par USB. Codex Quotas garde ses commandes, son stockage et ses réponses.

**Relais.** Commandes `account`, `renew`, `board`, `health`. `provision` trouve la carte et vérifie son firmware **avant** de demander le mot de passe Wi-Fi, explique un port qui a changé, occupé ou interdit, puis teste la liaison.

**Docker.** `install.sh`, version fixe de Claude Code, journaux limités en taille, contrôle de santé qui vérifie le certificat. Utilisateur non-root, système en lecture seule et autres restrictions conservés.

## 4. Revue de sécurité

| Point | Résultat |
| --- | --- |
| Vérification TLS | Toujours obligatoire, partout. L'ancien contrôle de santé de l'image l'ignorait en local : corrigé |
| Identifiants Claude | Jamais ouverts. Seules les commandes `claude` sont utilisées. L'e-mail est masqué à l'affichage |
| Journaux | Ni jeton, ni clé, ni mot de passe, ni contenu envoyé par un client. Vérifié sur le vrai conteneur |
| Fichiers privés | Créés en 0600 dans un dossier 0700. Le relais avertit si d'autres utilisateurs peuvent les lire |
| Connexions excessives | 16 au total, 8 par adresse, 12 secondes chacune. Vérifié avec des clients muets et très lents |
| Dépôt Git | Clés, certificats, jetons, réglages et sauvegardes ignorés |
| Devboard | Réglages effacés de la mémoire de travail après enregistrement. Le test USB n'affiche aucun réglage ni aucune mesure |
| Installateur | Rien n'est remplacé sans confirmation. Le port de Codex est refusé. Seul le projet Compose `claude-quotas` est touché |

## 5. Résultats des tests

| Vérification | Résultat |
| --- | --- |
| Tests automatiques, Python 3.9 et 3.13 (38 en version 1.0) | 78 réussis, dont 4 échanges TLS avec le vrai Mbed TLS 2.28.7 |
| Image Docker et installateur réels | 10 réussis : santé, HTTPS, jetons invalides, démonstration, persistance, sauvegarde, renouvellement, mise à jour, retour arrière, vrai Claude Code sans compte |
| Relais 1.0 installé à la main puis `install.sh update` et `rollback` | Réussi, même jeton et même certificat |
| Vrai firmware de la Devboard sur une carte simulée | Réussi, y compris Codex seul, passage d'une application à l'autre et configuration Codex |
| Écrans | 82 944 combinaisons sans chevauchement ni texte coupé |
| Détecteurs d'erreurs mémoire (ASan, UBSan) | Aucune erreur, application et firmware |
| Compilation Flipper | Firmware officiel stable et rc (API 88.2), Momentum mntm-012 (API 87.1) |
| Compilation ESP32-S2 | Réussie : 69 % de la mémoire programme, 17,6 % de la RAM statique |
| Préparation du catalogue Flipper (`bundle.py`) | Réussie. Aucune pull request envoyée |
| Relais en charge | 2,3 ms par requête, 30 Mo de mémoire, stable après 800 réponses et des connexions refusées en rafale |

Application : 5,6 Ko de code, fichier de 13 Ko (11 Ko en 1.0).

## 6. Pas vérifié

**Aucun essai matériel n'a été fait pour la 1.1.0.** Le Flipper et la Devboard ont été simulés, et aucun vrai compte Claude n'a été utilisé. À essayer :

- [ ] USB et Wi-Fi sur le vrai Flipper, tous les boutons, sortie propre.
- [ ] La Devboard avec l'adresse IP du relais : c'est la correction principale de cette version.
- [ ] `relay.py board test`, puis une coupure et un retour du Wi-Fi.
- [ ] Codex Quotas en Wi-Fi avec le nouveau firmware.
- [ ] La connexion d'un vrai compte par `install.sh`, et les limites par modèle de ton forfait.

## 7. Limites restantes

- `get_usage` est expérimental : une future version de Claude Code peut le changer. D'où la version fixe dans l'image.
- Les limites par modèle n'apparaissent que si Claude les donne. Quatre au maximum, avec des noms de 12 caractères.
- Une recherche DNS qui échoue bloque la Devboard environ 14 secondes. Avec une adresse IP, il n'y en a pas.
- La Devboard ne gère ni le Wi-Fi 5 GHz, ni les réseaux d'entreprise, ni IPv6. Les noms en `.local` n'ont pas été essayés.
- Ses réglages ne sont pas chiffrés dans sa mémoire flash.
- Le relais n'a pas été essayé sous macOS ni Windows. `install.sh` est prévu pour Linux.
- `install.sh` ne sauvegarde pas la connexion à Claude : après une perte du serveur, il faut se reconnecter.
