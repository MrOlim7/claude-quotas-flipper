# Rapport de la version 1.1.0

Ce rapport dit ce qui a changé et pourquoi, ce qui a été vérifié et comment, et ce qui ne l'a **pas** été. La procédure de mise à jour est dans [LISEZ-MOI.md](LISEZ-MOI.md#mise-à-jour-depuis-la-10), la liste courte dans [CHANGELOG.md](CHANGELOG.md).

## 1. La panne « Relay offline » avec une adresse IP

**Cause.** La Devboard utilise Mbed TLS 2.28.7. Sa fonction de vérification ne compare le serveur qu'aux entrées `DNS` du certificat et saute les entrées `IP`. La version 1.0 créait, pour une adresse, un certificat avec une entrée `IP` seule : correct pour un PC, toujours refusé par la carte. Le relais n'y était pour rien, et l'écran ne le disait pas.

**Reproduction.** De vrais échanges TLS avec Mbed TLS 2.28.7 compilé sur un ordinateur : même certificat, accepté par OpenSSL et refusé par Mbed TLS (`CN mismatch`).

**Correction, sans affaiblir TLS.** Deux corrections indépendantes, chacune suffisante :

1. Le firmware fait la comparaison manquante : les 4 octets de l'adresse demandée doivent être exactement ceux d'une entrée `IP` du certificat. Seule l'erreur de nom est alors levée. L'autorité, la signature, les dates et l'usage restent vérifiés par Mbed TLS (`relay_certificate.h`).
2. Les nouveaux certificats portent l'adresse sous les deux formes, ce qui suffit au firmware 1.0.

Les tests refusent un certificat d'une autre adresse, d'une autre autorité ou expiré. En retirant volontairement la comparaison, ou en levant toutes les erreurs, ces tests échouent bien.

### Régression trouvée au premier essai matériel

Le premier firmware 1.1.0 ouvrait et vérifiait bien la connexion, puis `relay.py board test` s'arrêtait sur `network fail -1`. Claude **et** Codex étaient touchés en Wi-Fi.

**Cause.** Le firmware 1.1 ouvre lui-même la connexion TLS, puis la confie à `HTTPClient`. Or `begin(client, url)` d'Arduino ESP32 2.0.17 passe par `beginInternal()`, qui compare le nom demandé à celui de la requête précédente. Sur un objet neuf, ce nom est vide : il voit un changement de serveur et ferme la connexion. `GET()` essaie alors d'en ouvrir une autre, sans l'autorité du relais, et le framework la refuse avec `-1`. Aucune donnée n'est partie sans vérification.

**Correction.** `begin(client, hôte, port, chemin, true)` enregistre seulement ses arguments et garde la connexion vérifiée. Rien ne change dans les contrôles TLS. Si la connexion se perd avant la requête, une seconde reste refusée.

**Pourquoi les tests ne l'avaient pas vue.** Leur imitation de `HTTPClient` ne fermait pas la connexion. `test_https.py` fait maintenant tourner le firmware avec les vrais `HTTPClient`, `WiFiClientSecure`, `ssl_client` et Mbed TLS, contre le vrai relais. Avec l'ancien code, il échoue avec le même message que la carte. L'imitation rapide a aussi été corrigée, et les deux tournent à chaque envoi sur GitHub.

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
| Tests automatiques, Python 3.9 et 3.13 (38 en version 1.0) | 82 réussis, dont 8 avec le vrai Mbed TLS 2.28.7 |
| Image Docker et installateur réels | 10 réussis : santé, HTTPS, jetons invalides, démonstration, persistance, sauvegarde, renouvellement, mise à jour, retour arrière, vrai Claude Code sans compte |
| Relais 1.0 installé à la main puis `install.sh update` et `rollback` | Réussi, même jeton et même certificat |
| Vrai firmware de la Devboard sur une carte simulée | Réussi, y compris Codex seul, passage d'une application à l'autre et configuration Codex |
| Firmware avec les vraies bibliothèques réseau d'Arduino ESP32 2.0.17 | Réussi avec une adresse et un nom, mauvais jeton, mauvais certificat, connexion perdue |
| Les deux profils sur la même carte simulée, avec le relais Codex Quotas d'origine | Réussi, lectures alternées |
| Écrans | 82 944 combinaisons sans chevauchement ni texte coupé |
| Détecteurs d'erreurs mémoire (ASan, UBSan) | Aucune erreur, application et firmware |
| Compilation Flipper | Firmware officiel stable et rc (API 88.2), Momentum mntm-012 (API 87.1) |
| Compilation ESP32-S2 | Réussie : 69 % de la mémoire programme, 17,6 % de la RAM statique |
| Préparation du catalogue Flipper (`bundle.py`) | Réussie. Aucune pull request envoyée |
| Relais en charge | 2,3 ms par requête, 30 Mo de mémoire, stable après 800 réponses et des connexions refusées en rafale |

Application : 5,6 Ko de code, fichier de 13 Ko (11 Ko en 1.0).

## 6. Essai sur le vrai matériel

Fait par l'auteur du projet le 31 décembre 2026, avec le firmware corrigé.

| Vérification | Résultat |
| --- | --- |
| Relais Docker 1.1.0 | Validé |
| Devboard avec le firmware corrigé, les deux profils conservés | Validé |
| Claude Quotas avec la Devboard | Validé |
| Codex Quotas avec le même firmware | Validé |

Le premier essai, avec le firmware précédent, avait échoué sur la régression décrite plus haut. Il utilisait un nom DNS.

### Pas encore validé sur le matériel

Ces points réussissent en simulation, mais personne n'a confirmé les avoir essayés sur une vraie carte ou un vrai Flipper :

- [ ] La Devboard avec l'**adresse IPv4** du relais, sans nom DNS.
- [ ] La **reconnexion** après une coupure du Wi-Fi.
- [ ] Le mode USB de la version 1.1.0 (celui de la 1.0 avait été validé sur Momentum).
- [ ] L'application sur le firmware officiel du Flipper : le Flipper des essais est sous Momentum.
- [ ] Les pages des limites par modèle, avec un forfait qui en a.
- [ ] L'affichage des valeurs anciennes quand le relais s'arrête.

## 7. Limites restantes

- `get_usage` est expérimental : une future version de Claude Code peut le changer. D'où la version fixe dans l'image.
- Les limites par modèle n'apparaissent que si Claude les donne. Quatre au maximum, avec des noms de 12 caractères.
- Une recherche DNS qui échoue bloque la Devboard environ 14 secondes. Avec une adresse IP, il n'y en a pas.
- La Devboard ne gère ni le Wi-Fi 5 GHz, ni les réseaux d'entreprise, ni IPv6. Les noms en `.local` n'ont pas été essayés.
- Ses réglages ne sont pas chiffrés dans sa mémoire flash.
- Le relais n'a pas été essayé sous macOS ni Windows. `install.sh` est prévu pour Linux.
- `install.sh` ne sauvegarde pas la connexion à Claude : après une perte du serveur, il faut se reconnecter.
