# Claude Quotas pour Flipper Zero

Affiche ce qu'il reste de ton forfait Claude sur le Flipper Zero : la **session de 5 heures**, la **limite hebdomadaire**, les **limites hebdomadaires propres à un modèle** quand ton forfait en a, et le temps avant chaque réinitialisation. L'application fonctionne en **USB**, ou en **Wi-Fi** avec la Devboard officielle et un relais hébergé sur ton homelab.

[Journal des versions](CHANGELOG.md) (en anglais) · [Mise à jour depuis la 1.0](#mise-à-jour-depuis-la-10) · [Rapport de la 1.1.0](RAPPORT-1.1.0.md)

**[Télécharger la dernière version](https://github.com/MrOlim7/claude-quotas-flipper/releases/latest)** : applications, firmware de la Devboard et sommes de contrôle.

**Compatible avec [Codex Quotas](https://github.com/MrOlim7/codex-quotas-flipper)**, la même application pour ChatGPT et Codex. Une seule Devboard avec ce firmware sert les deux applications, chacune avec son relais et ses réglages : on passe de l'une à l'autre sans reflasher la carte.

Application communautaire non officielle, sans lien avec Anthropic.

## Comment ça marche

```
Claude Code  ->  relais (PC ou serveur)  ->  câble USB              ->  Flipper Zero
                                         ->  HTTPS, Devboard, GPIO  ->
```

Le relais lance le programme `claude` installé sur ta machine et lui demande les données de son propre écran `/usage`. Aucun message n'est envoyé à Claude : une lecture ne consomme rien de ton forfait. Claude Code gère seul la connexion au compte. Le relais n'ouvre jamais tes identifiants, et le Flipper comme la Devboard ne reçoivent que des pourcentages, des délais et des noms de modèles.

- Il faut un forfait Claude avec des limites d'utilisation (Pro, Max, Team...) et une version récente de [Claude Code](https://code.claude.com/docs/en/setup). Une clé API n'a pas ces limites.
- Rien n'est lu tant qu'aucun écran ne le demande. Les lectures sont espacées d'au moins deux minutes et partagées entre tous les écrans.
- L'application montre les limites que Claude donne pour ton forfait, et seulement celles-là. Une valeur absente s'affiche « Inconnu », jamais sous forme d'estimation.
- Anthropic qualifie cette requête de Claude Code (`get_usage`) d'expérimentale. Si une future version la modifie, le Flipper affichera « Claude absent » plutôt qu'une valeur fausse, et il faudra mettre à jour le relais.

## Boutons

| Bouton | Action |
| --- | --- |
| Gauche / Droite | Changer de page. S'il n'y en a qu'une : pourcentage restant ou utilisé |
| OK | Restant, utilisé, puis temps avant réinitialisation |
| OK long | Anglais / français |
| Haut | USB / Wi-Fi |
| Bas | Redemander tout de suite. Le relais peut renvoyer une mesure de moins de deux minutes |
| Retour | Quitter |

La langue, le type de pourcentage et le mode USB/Wi-Fi sont gardés d'un lancement à l'autre. En cas de problème, les dernières valeurs restent affichées en grisé, avec **leur âge** et la cause. En bas à gauche, un carré plein veut dire « en direct », un carré vide « en attente » et un point d'exclamation « problème ».

## Mode USB

1. Installe l'application depuis le catalogue Flipper quand elle y sera publiée. En attendant, copie `claude_quotas.fap` dans `SD Card/apps/Tools` avec qFlipper : sur **Momentum mntm-012**, prends le fichier déjà compilé [momentum/claude_quotas.fap](momentum/claude_quotas.fap) ; sur le firmware officiel, prends `claude_quotas-official.fap` dans la [dernière version](https://github.com/MrOlim7/claude-quotas-flipper/releases/latest) et renomme-le `claude_quotas.fap`, ou compile-la (voir plus bas).
2. Sur le PC, dans le dossier `relay` :

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python relay.py account login   # une seule fois
.venv/bin/python relay.py check           # affiche tes quotas, sans Flipper
.venv/bin/python relay.py usb             # ajoute --demo pour des valeurs fictives
```

3. Ferme qFlipper, ouvre **Apps > Tools > Claude Quotas** et branche le câble.

Sous Linux, ton utilisateur peut avoir besoin du groupe `dialout` : `sudo usermod -aG dialout "$USER"`, puis ferme et rouvre ta session. Sous Windows, utilise `.venv\Scripts\python`. Le relais USB est testé sous Linux. macOS et Windows utilisent le même code, mais n'ont pas été essayés.

## Mode Wi-Fi avec ton homelab

### 1. Le relais

**N'ouvre jamais le port du relais sur Internet.** Connecte Claude Code séparément sur le serveur : c'est plus simple et plus sûr que de copier les identifiants de ton PC.

**Avec Docker** (Linux, Docker et son plugin Compose) :

```sh
git clone https://github.com/MrOlim7/claude-quotas-flipper && cd claude-quotas-flipper
./install.sh
```

L'installateur vérifie les dépendances et le port, propose les adresses du serveur, construit l'image, crée le certificat, guide la connexion à Claude, démarre le relais, le vérifie comme le ferait la Devboard, puis écrit dans `relay/devboard-setup/` les trois fichiers utiles à l'étape suivante. Tu peux le relancer à tout moment : il termine ce qui manque et ne remplace rien. Il ne touche jamais au relais de Codex Quotas.

| Commande | Rôle |
| --- | --- |
| `./install.sh status` | Relais, certificat, compte, puis diagnostic complet |
| `./install.sh account login` | Se reconnecter. Aussi `status`, `switch` pour changer de compte et `logout` |
| `./install.sh update` | Reconstruit depuis ce dossier et redémarre. Revient seul en arrière si la nouvelle version ne démarre pas |
| `./install.sh rollback` | Revient à l'image d'avant la dernière mise à jour |
| `./install.sh backup`, `restore FICHIER` | Réglages, certificat et jeton. La connexion à Claude n'est pas dans la sauvegarde |
| `./install.sh renew` | Nouveau certificat et nouveau jeton. `--token-only` garde le certificat, `--undo` revient en arrière |
| `./install.sh export` | Recrée `devboard-setup/` |

Sans question : `./install.sh --yes --address 192.168.1.20 [--name quota.home.arpa] [--port 8766] [--no-login] [--demo]`. Les réglages sont dans `relay/.env`, voir [.env.example](relay/.env.example).

<details><summary>À la main, sans install.sh</summary>

```sh
cd relay
cp .env.example .env                  # mets l'adresse du serveur dans RELAY_BIND
docker compose build
docker compose run --rm relay init --host 192.168.1.20
docker compose run --rm relay account login
docker compose up -d
docker compose cp relay:/data/.config/claude-quotas/ca.crt .
docker compose cp relay:/data/.config/claude-quotas/token .
```

</details>

**Sans Docker**, avec ce dépôt cloné dans `~/claude-quotas`, Python 3.9+, OpenSSL et Claude Code :

```sh
cd ~/claude-quotas/relay
python3 relay.py account login
python3 relay.py init --host 192.168.1.20
echo "RELAY_BIND=192.168.1.20" > ~/.config/claude-quotas/network.env
mkdir -p ~/.config/systemd/user && cp claude-quotas.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now claude-quotas
sudo loginctl enable-linger "$USER"   # démarrage avec la machine
```

`https://<serveur>:8766/healthz` répond `ok` pour ta supervision, sans donnée du compte. Codex Quotas utilise le port 8765 : les deux relais tournent côte à côte.

#### Adresse ou nom ?

| Utilisé par la Devboard | Certificat créé par la 1.0 | Certificat créé par la 1.1 |
| --- | --- | --- |
| Adresse IPv4, firmware 1.1 | Fonctionne | Fonctionne |
| Adresse IPv4, firmware 1.0 | Échoue : « Relais absent » | Fonctionne |
| Nom de ton serveur DNS, comme `quota.home.arpa` | Fonctionne | Fonctionne |
| Nom dans le `/etc/hosts` d'un ordinateur | Échoue : la Devboard ne le voit pas | Échoue |
| Nom en `.local` | Dépend du réseau, non testé | Dépend du réseau, non testé |
| Adresse IPv6 | Non prise en charge | Non prise en charge |

Le nom DNS a été essayé sur une vraie Devboard. Les lignes IPv4 sont vérifiées avec les mêmes bibliothèques réseau sur un ordinateur, pas encore sur une carte.

Le plus simple est l'adresse IPv4, réservée dans ton routeur. `init --host` peut être répété pour autoriser plusieurs adresses et noms dans un même certificat.

### 2. La Devboard

Ce firmware sert aussi [**Codex Quotas**](https://github.com/MrOlim7/codex-quotas-flipper). Chaque application a ses propres réglages sur la carte : flasher conserve ceux de Codex, et Claude Quotas a besoin de sa propre configuration avec `provision`, ci-dessous.

Récupère les quatre fichiers `.bin` dans la [dernière version](https://github.com/MrOlim7/claude-quotas-flipper/releases/latest), ou compile-les. Débranche la carte du Flipper, connecte-la au PC, maintiens **BOOT**, appuie sur **RESET**, relâche **BOOT**, puis :

```sh
.venv/bin/python -m pip install 'esptool>=5,<6'
.venv/bin/python -m esptool --chip esp32s2 --port /dev/ttyACM0 --before no-reset --after no-reset write-flash \
  0x1000 bootloader.bin 0x8000 partitions.bin 0xe000 boot_app0.bin 0x10000 firmware.bin
```

Si la carte a déjà le firmware Codex Quotas ou Claude Quotas, écris seulement `0x10000 firmware.bin` pour garder ses réglages.

Copie `devboard-setup` du serveur vers le dossier `relay` de ce PC, appuie sur **RESET** et configure la carte :

```sh
.venv/bin/python relay.py doctor --setup devboard-setup      # ce PC atteint-il le relais ?
.venv/bin/python relay.py provision --setup devboard-setup   # trouve la carte, demande le Wi-Fi, puis teste
```

Sans ce dossier, donne `--url https://192.168.1.20:8766/v1/quotas --ca ca.crt --token-file token`. `provision` vérifie la carte avant de demander quoi que ce soit de privé, et ne modifie jamais les réglages de Codex. Supprime `devboard-setup` du PC quand tout fonctionne.

### 3. Le Flipper

Flipper **éteint**, branche la Devboard. Allume-le, ouvre Claude Quotas et appuie sur **Haut**. La première connexion peut prendre une vingtaine de secondes. La carte coupe sa radio deux minutes après la fermeture de l'application, pour économiser la batterie.

| LED | Signification |
| --- | --- |
| Bleu | Démarrage |
| Cyan | Wi-Fi connecté |
| Vert | Mesure envoyée au Flipper |
| Rouge | Wi-Fi perdu ou introuvable |
| Orange | Problème de relais ou d'heure |

## Dépannage

Commence par `./install.sh status` sur le serveur, puis `relay.py board test` avec la Devboard branchée au PC : la carte essaie elle-même le Wi-Fi, l'heure, le DNS, le certificat, le jeton et Claude, et nomme l'étape qui échoue.

| À l'écran | Que faire |
| --- | --- |
| Ferme qFlipper | Un autre programme occupe le port USB |
| Lance le relais | Lance `relay.py usb` et vérifie le câble |
| Sans Devboard | Vérifie la carte et son firmware |
| GPIO occupe | Ferme ce qui utilise les broches série |
| Devboard a regler | Lance `relay.py provision` |
| Pas de Wi-Fi | Vérifie le nom, le mot de passe et la couverture 2,4 GHz |
| Heure absente | La carte a besoin d'un serveur de temps : voir `provision --ntp` |
| Erreur DNS | Le réseau Wi-Fi ne connaît pas le nom du relais. Utilise l'adresse |
| Relais absent | Le serveur ne répond pas : adresse, pare-feu, Wi-Fi invité |
| Certificat refuse | Mauvaise adresse ou ancien `ca.crt`. Recopie `devboard-setup` et relance `provision` |
| Pas un relais | Autre chose répond à cette adresse et ce port |
| Jeton refuse | Relance `provision` avec le jeton actuel |
| Connecte Claude | Déconnecté ou expiré : `./install.sh account login`, ou `relay.py account login`. Un jeton `claude setup-token` ne suffit pas |
| Claude absent | Regarde le journal du relais. Il réessaie tout seul |
| Aucun quota | Ton forfait n'a pas de limite 5 h ou hebdomadaire |
| A verifier | L'heure de réinitialisation est passée, une nouvelle mesure arrive |
| App too new | L'application a été compilée pour une autre version du firmware, voir « Compiler et tester » |

- **La Devboard n'est pas trouvée** : utilise un câble de données et appuie sur RESET sans BOOT. Le numéro du port change souvent après un flash ou un redémarrage : n'indique pas `--port`, le relais la cherche seul.
- **`doctor` réussit mais pas la Devboard** : ton PC utilise peut-être un autre serveur DNS ou un autre réseau qu'elle. `relay.py board test` le dit.
- **Journaux** : `docker compose logs relay` dans `relay`, ou `journalctl --user -u claude-quotas`.

## Certificats et jetons

Le certificat est valable dix ans. Renouvelle-le quand l'adresse change (`./install.sh renew --address 192.168.1.21`), et renouvelle au moins le jeton si tu perds une carte ou un dossier `devboard-setup` : les anciens cessent aussitôt de fonctionner.

```sh
./install.sh renew                    # ou --token-only
python3 relay.py renew                # sans Docker, puis redémarre le service
```

Relance ensuite `provision` pour chaque Devboard. `--undo` reprend le certificat et le jeton précédents. Pour les effacer définitivement, supprime le dossier `claude-quotas.previous`, à côté des réglages du relais.

## Mettre Claude Code à jour

L'image contient une version testée de Claude Code, aujourd'hui la **2.1.358**, qui ne se met jamais à jour seule. Pour en essayer une autre, mets `RELAY_CLAUDE_VERSION` dans `relay/.env`, puis :

```sh
./install.sh update
docker compose --project-directory relay exec relay python3 /app/relay.py check
```

Si `check` échoue, enlève la ligne et lance `./install.sh rollback`. Dans le projet, change la version dans `relay/Dockerfile`, `relay/compose.yaml` et `relay/.env.example` : les tests Docker vérifient le vrai programme sans compte, et un vrai `check` reste à faire à la main.

## Mise à jour depuis la 1.0

Rien n'est perdu : le certificat, le jeton, la connexion et les réglages de la carte gardent leur format. Les parties se mettent à jour dans n'importe quel ordre.

1. **Relais avec Docker** : `git pull`, puis `./install.sh update`. Il reconnaît un relais installé à la main avec la 1.0, sauvegarde ses réglages et garde son adresse, son jeton et sa connexion. Pour revenir en arrière : `./install.sh rollback`.
   **Sans Docker** : `git pull`, puis `systemctl --user restart claude-quotas`.
2. **Devboard** : écris seulement `0x10000 firmware.bin`. Les réglages Claude et Codex restent. Pas besoin de `provision`.
3. **Application** : remplace `claude_quotas.fap`. La langue, le pourcentage et le mode sont gardés.

Si tu es passé à un nom DNS à cause de « Relais absent », il continue de fonctionner. Pour revenir à l'adresse : `./install.sh renew --address 192.168.1.20`, ou `relay.py renew --host 192.168.1.20` sans Docker, puis `provision`.

## Sécurité

- La vérification TLS est toujours active. La Devboard ne fait confiance qu'à l'autorité privée créée avec ton relais, dont la clé n'est pas conservée.
- Le conteneur tourne avec un utilisateur ordinaire, un système en lecture seule, aucun privilège, et des limites de mémoire et de processus.
- Les journaux contiennent les pourcentages et l'adresse des clients refusés, rien d'autre : ni jeton, ni mot de passe, ni donnée du compte.
- Les réglages de la Devboard sont enregistrés sans chiffrement dans sa mémoire, comme sur la plupart des cartes ESP32. Quelqu'un qui a la carte en main peut y lire le mot de passe Wi-Fi et le jeton du relais : renouvelle le jeton si tu la perds.

## Compiler et tester

```sh
cd flipper && ufbt                                   # dist/claude_quotas.fap
pio run -d devboard                                  # firmware de la Devboard
python -m unittest discover -s tests -v              # avec pyserial et un compilateur C/C++
DOCKER_TESTS=1 python -m unittest discover -s tests -p test_docker.py -v
```

Pour Momentum, charge son SDK une fois avant de lancer `ufbt`. Si le Flipper affiche « App too new », l'application a été compilée pour une autre version du firmware : prends le SDK de la tienne.

```sh
ufbt update --hw-target=f7 --url=https://github.com/Next-Flip/Momentum-Firmware/releases/download/mntm-012/flipper-z-f7-sdk-mntm-012.zip
```

Les tests font tourner l'application et le firmware de la Devboard sur un ordinateur, avec un Flipper simulé, un faux `claude`, des ports série virtuels et du vrai HTTPS local. Aucun compte n'est utilisé. Les tests Docker et Mbed TLS sont ignorés tant qu'on ne les demande pas : leurs fichiers expliquent comment les lancer.

Pour publier l'application : [PUBLIER.md](PUBLIER.md). Licence : [GPL-3.0](LICENSE).
