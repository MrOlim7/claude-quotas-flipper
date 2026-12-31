# Publier Claude Quotas dans le catalogue Flipper

## 1. Essayer sur le vrai matériel

Les tests automatiques ne remplacent pas un Flipper. À vérifier avant l'envoi :

- [ ] USB : `relay.py usb --demo`, puis sans `--demo`. Débrancher et rebrancher le câble.
- [ ] Tous les boutons, puis quitter : qFlipper doit se reconnecter normalement.
- [ ] Wi-Fi : valeurs réelles, puis arrêter le relais. L'âge et la cause doivent s'afficher.
- [ ] Codex Quotas fonctionne toujours en Wi-Fi avec le nouveau firmware de la Devboard.

## 2. Captures d'écran

Les trois images de `flipper/catalog/` sont dessinées par `tools/render_screens.py` avec le code de l'application, des valeurs fictives, et les dimensions et couleurs exactes de qFlipper. Le catalogue l'autorise pour les applications qui prennent le contrôle de l'USB, ce que fait le mode USB.

Les vraies captures restent préférables, et elles sont possibles en **mode Wi-Fi**, qui laisse l'USB à qFlipper. Remplace les fichiers par les PNG de qFlipper, sans les modifier.

## 3. Envoyer

1. Vérifie que le dépôt est public et que tout est poussé sur `main`.
2. Dans ton fork de [flipper-application-catalog](https://github.com/flipperdevices/flipper-application-catalog), crée une branche `mrolim7/claude_quotas_1.0`.
3. Copie `flipper/catalog/manifest.yml` vers `applications/Tools/claude_quotas/manifest.yml` et mets dans `commit_sha` le résultat complet de `git rev-parse origin/main`.
4. Valide, puis ouvre la pull request :

```sh
python3 -m venv venv && . venv/bin/activate
pip install -r tools/requirements.txt
python3 tools/bundle.py --nolint applications/Tools/claude_quotas/manifest.yml bundle.zip
```

Dans le modèle de pull request, garde la liste du relecteur et remplis honnêtement la partie **AI usage disclosure** : ce code a été écrit avec Claude.

Pour une mise à jour, augmente `fap_version` dans `application.fam`, complète `catalog/changelog.md` et change `commit_sha`. Recompile aussi `momentum/claude_quotas.fap` avec le SDK de Momentum.
