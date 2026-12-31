# Publier Claude Quotas dans le catalogue Flipper

## 1. Essayer sur le vrai matériel

Les tests automatiques ne remplacent pas un Flipper. État pour la version 1.1.0 (détails dans [RAPPORT-1.1.0.md](RAPPORT-1.1.0.md)) :

- [x] Claude Quotas en Wi-Fi, avec le relais Docker et la Devboard.
- [x] Codex Quotas fonctionne toujours en Wi-Fi avec le nouveau firmware de la Devboard.
- [ ] L'application sur le **firmware officiel** du Flipper : c'est celui que visent les relecteurs du catalogue.
- [ ] USB : `relay.py usb --demo`, puis sans `--demo`. Débrancher et rebrancher le câble.
- [ ] Les pages Gauche / Droite si ton forfait a des limites par modèle, et leur absence sinon.
- [ ] Tous les boutons, puis quitter : qFlipper doit se reconnecter normalement.
- [ ] Arrêter le relais pendant l'affichage. L'âge et la cause doivent s'afficher.
- [ ] Wi-Fi avec l'**adresse IP** du relais, et pas seulement un nom DNS.
- [ ] Couper puis rétablir le Wi-Fi : la carte doit se reconnecter seule.

## 2. Captures d'écran

Les quatre images de `flipper/catalog/` sont dessinées par `tools/render_screens.py` avec le code de l'application, des valeurs fictives, et les dimensions et couleurs exactes de qFlipper. Le script refuse tout chevauchement sur plus de 80 000 combinaisons. Le catalogue l'autorise pour les applications qui prennent le contrôle de l'USB, ce que fait le mode USB.

Les vraies captures restent préférables, et elles sont possibles en **mode Wi-Fi**, qui laisse l'USB à qFlipper. Remplace les fichiers par les PNG de qFlipper, sans les modifier.

## 3. Envoyer

1. Vérifie que le dépôt est public, que la version est fusionnée dans `main` et que le [workflow Build](https://github.com/MrOlim7/claude-quotas-flipper/actions/workflows/build.yml) est vert. La [version publiée](https://github.com/MrOlim7/claude-quotas-flipper/releases/latest) contient les fichiers compilés et leurs sommes de contrôle.
2. Dans ton fork de [flipper-application-catalog](https://github.com/flipperdevices/flipper-application-catalog), crée une branche `mrolim7/claude_quotas_1.1`.
3. Copie `flipper/catalog/manifest.yml` vers `applications/Tools/claude_quotas/manifest.yml` et mets dans `commit_sha` le résultat complet de `git rev-parse origin/main`.
4. Valide, puis ouvre la pull request :

```sh
python3 -m venv venv && . venv/bin/activate
pip install -r tools/requirements.txt
python3 tools/bundle.py --nolint applications/Tools/claude_quotas/manifest.yml bundle.zip
```

Dans le modèle de pull request, garde la liste du relecteur et remplis honnêtement la partie **AI usage disclosure** : ce code a été écrit avec Claude.

Pour une mise à jour, augmente la version partout (`tests/test_versions.py` vérifie qu'aucun fichier n'est oublié), complète `CHANGELOG.md` et `flipper/catalog/changelog.md`, puis change `commit_sha`. Recompile aussi `momentum/claude_quotas.fap` avec le SDK de Momentum.
