# Claude Quotas pour Flipper Zero

Affiche ce qu'il reste de ton forfait Claude sur le Flipper Zero : la **session de 5 heures**, la **limite hebdomadaire** et le temps avant chaque réinitialisation. L'application fonctionne en **USB**, ou en **Wi-Fi** avec la Devboard officielle et un relais hébergé sur ton homelab.

Application communautaire non officielle, sans lien avec Anthropic.

## Comment ça marche

```
Claude Code  ->  relais (PC ou serveur)  ->  câble USB              ->  Flipper Zero
                                         ->  HTTPS, Devboard, GPIO  ->
```

Le relais lance le programme `claude` installé sur ta machine et lui demande les données de son propre écran `/usage`. Aucun message n'est envoyé à Claude : une lecture ne consomme rien de ton forfait. Claude Code gère seul la connexion au compte. Le relais n'ouvre jamais tes identifiants, et le Flipper comme la Devboard ne reçoivent que des pourcentages et des délais.

- Il faut un forfait Claude avec des limites d'utilisation (Pro, Max, Team...) et une version récente de [Claude Code](https://code.claude.com/docs/en/setup). Une clé API n'a pas ces limites.
- Rien n'est lu tant qu'aucun écran ne le demande. Les lectures sont espacées d'au moins deux minutes et partagées entre tous les écrans.
- Anthropic qualifie cette requête de Claude Code (`get_usage`) d'expérimentale. Si une future version la modifie, le Flipper affichera « Claude absent » plutôt qu'une valeur fausse, et il faudra mettre à jour le relais.

## Boutons

| Bouton | Action |
| --- | --- |
| Gauche / Droite | Pourcentage restant ou utilisé |
| OK | Temps avant réinitialisation |
| OK long | Anglais / français |
| Haut | USB / Wi-Fi |
| Bas | Redemander tout de suite. Le relais peut renvoyer une mesure de moins de deux minutes |
| Retour | Quitter |

La langue, le type de pourcentage et le mode USB/Wi-Fi sont gardés d'un lancement à l'autre. En cas de problème, les dernières valeurs restent affichées avec **leur âge** et la cause.

## Mode USB

1. Installe l'application depuis le catalogue Flipper quand elle y sera publiée. En attendant, copie `claude_quotas.fap` dans `SD Card/apps/Tools` avec qFlipper : sur **Momentum mntm-012**, prends le fichier déjà compilé [momentum/claude_quotas.fap](momentum/claude_quotas.fap) ; sur le firmware officiel, compile-la (voir plus bas).
2. Sur le PC, connecte-toi avec `claude auth login`, puis dans le dossier `relay` :

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python relay.py check       # affiche tes quotas, sans Flipper
.venv/bin/python relay.py usb         # ajoute --demo pour des valeurs fictives
```

3. Ferme qFlipper, ouvre **Apps > Tools > Claude Quotas** et branche le câble.

Sous Linux, ton utilisateur peut avoir besoin du groupe `dialout` : `sudo usermod -aG dialout "$USER"`, puis ferme et rouvre ta session. Sous Windows, utilise `.venv\Scripts\python`. Le relais USB est testé sous Linux. macOS et Windows utilisent le même code, mais n'ont pas été essayés.

## Mode Wi-Fi avec ton homelab

### 1. Le relais

Donne une adresse fixe au serveur et, si possible, un nom DNS local comme `quota.home.arpa`. **N'ouvre jamais le port du relais sur Internet.** Connecte Claude Code séparément sur le serveur : c'est plus simple et plus sûr que de copier les identifiants de ton PC.

**Avec Docker**, dans `relay` :

```sh
cp .env.example .env                  # mets l'adresse du serveur dans RELAY_BIND
docker compose build
docker compose run --rm relay init --host quota.home.arpa
docker compose run --rm --entrypoint claude relay auth login
docker compose run --rm relay check
docker compose up -d
docker compose cp relay:/data/.config/claude-quotas/ca.crt .
docker compose cp relay:/data/.config/claude-quotas/token .
```

`auth login` affiche une adresse à ouvrir dans ton navigateur, puis demande le code obtenu. Le volume `data` garde la connexion, le certificat et le jeton. Pour mettre Claude Code à jour : `docker compose build --no-cache && docker compose up -d`.

**Sans Docker**, avec ce dépôt cloné dans `~/claude-quotas`, Python 3.9+, OpenSSL et Claude Code :

```sh
cd ~/claude-quotas/relay
claude auth login
python3 relay.py init --host quota.home.arpa
echo "RELAY_BIND=192.168.1.20" > ~/.config/claude-quotas/network.env
mkdir -p ~/.config/systemd/user && cp claude-quotas.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now claude-quotas
sudo loginctl enable-linger "$USER"   # démarrage avec la machine
journalctl --user -u claude-quotas -n 20
```

`--host` est le nom ou l'adresse que la Devboard utilisera. Le port est 8766 : le relais peut tourner à côté de celui de Codex Quotas (8765). `https://<serveur>:8766/healthz` répond `ok` pour ta supervision, sans donnée du compte.

### 2. La Devboard

Ce firmware sert aussi [**Codex Quotas**](https://github.com/MrOlim7/codex-quotas-flipper) : une carte déjà configurée fonctionne avec les deux applications, sans refaire sa configuration.

Récupère les quatre fichiers `.bin` dans l'artefact `claude-quotas-devboard` du [workflow Build](https://github.com/MrOlim7/claude-quotas-flipper/actions/workflows/build.yml), ou compile-les. Débranche la carte du Flipper, connecte-la au PC, maintiens **BOOT**, appuie sur **RESET**, relâche **BOOT**, puis :

```sh
.venv/bin/python -m pip install 'esptool>=5,<6'
.venv/bin/python -m esptool --chip esp32s2 --port /dev/ttyACM0 --before no-reset --after no-reset write-flash \
  0x1000 bootloader.bin 0x8000 partitions.bin 0xe000 boot_app0.bin 0x10000 firmware.bin
```

Si la carte a déjà le firmware Codex Quotas, écris seulement `0x10000 firmware.bin` pour garder sa configuration.

Copie `ca.crt` et `token` du serveur vers le PC (jamais `server.key`), appuie sur **RESET** et configure la carte. Le port a pu changer.

```sh
.venv/bin/python relay.py doctor --url https://quota.home.arpa:8766/v1/quotas --ca ca.crt --token-file token
.venv/bin/python relay.py provision --port /dev/ttyACM0 \
  --url https://quota.home.arpa:8766/v1/quotas --ca ca.crt --token-file token
```

`doctor` distingue les problèmes de DNS, de certificat, de jeton et de Claude.

Le certificat est valable dix ans. Si tu perds la carte, supprime la configuration du relais, relance `init` puis `provision` : l'ancien jeton ne marche plus.

### 3. Le Flipper

Flipper **éteint**, branche la Devboard. Allume-le, ouvre Claude Quotas et appuie sur **Haut**. La première connexion peut prendre une vingtaine de secondes. La carte coupe sa radio deux minutes après la fermeture de l'application, pour économiser la batterie.

| LED | Signification |
| --- | --- |
| Bleu | Démarrage |
| Cyan | Wi-Fi connecté |
| Vert | Mesure envoyée au Flipper |
| Rouge | Wi-Fi perdu ou introuvable |
| Orange | Problème de relais ou d'heure |

## Messages

| À l'écran | Que faire |
| --- | --- |
| Ferme qFlipper | Un autre programme occupe le port USB |
| Lance le relais | Lance `relay.py usb` et vérifie le câble |
| Devboard absente | Vérifie la carte et son firmware |
| GPIO occupe | Ferme ce qui utilise les broches série |
| Devboard a regler | Lance `relay.py provision` |
| Pas de Wi-Fi | Vérifie le nom, le mot de passe et la couverture 2,4 GHz |
| Heure absente | La carte a besoin d'un serveur de temps : voir `provision --ntp` |
| Relais absent | Vérifie le serveur avec `relay.py doctor` |
| Jeton refuse | Relance `provision` avec le jeton actuel |
| Connecte Claude | Lance `claude auth login` là où tourne le relais. Un jeton `claude setup-token` ne suffit pas |
| Claude absent | Regarde le journal du relais. Il réessaie tout seul |
| Aucun quota | Ton forfait n'a pas de limite 5 h ou hebdomadaire |
| A verifier | L'heure de réinitialisation est passée, une nouvelle mesure arrive |

## Compiler et tester

```sh
cd flipper && ufbt                                   # dist/claude_quotas.fap
pio run -d devboard                                  # firmware de la Devboard
python -m unittest discover -s tests -v              # avec pyserial et un compilateur C/C++
```

Pour Momentum, charge son SDK une fois avant de lancer `ufbt`. Si le Flipper affiche « App too new », l'application a été compilée pour une autre version du firmware : prends le SDK de la tienne.

```sh
ufbt update --hw-target=f7 --url=https://github.com/Next-Flip/Momentum-Firmware/releases/download/mntm-012/flipper-z-f7-sdk-mntm-012.zip
```

Pour publier l'application : [PUBLIER.md](PUBLIER.md). Licence : [GPL-3.0](LICENSE).
