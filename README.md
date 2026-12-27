# SardiPing

Surveillance de la connexion Internet pour Windows, 100 % locale : latence, gigue, pertes, débit utilisé, coupures,
tests de débit à la demande et diagnostic prudent. SardiPing fait partie de la suite
[ReefKit](https://github.com/AoHaneX/reefkit) (mascotte : une sardine pixel-art, voir [`ASSETS.md`](ASSETS.md)).

- **Local d'abord** : pas de compte, pas de télémétrie, pas de publicité. L'historique reste dans
  `%LOCALAPPDATA%\BlueShrimp\SardiPing` (SQLite, 30 jours de détail par défaut).
- **Une fenêtre compacte** (≈ 380 × 390, ouverte au démarrage, sans cadre Windows : barre de titre ReefKit avec épingle,
  options, réduire, fermer) : six modules remplaçables (glisser-déposer, clic droit), évolution en temps réel repliable,
  toujours au premier plan en option, zone de notification.
- **Une fenêtre complète** (≈ 1100 × 750) : Dashboard, Tests de débit, Modules (tous les modules de la compacte d'un coup, valeurs en direct), Diagnostic, Historique, Applications (ce que chaque programme consomme), Paramètres.
- **Honnête sur ce qu'il mesure** : le débit *utilisé* (ce que votre PC transfère) n'est jamais confondu avec le débit
  *mesuré* par un test ; un diagnostic dit « probable », jamais « panne de votre fournisseur » ; une veille ou une pause
  n'est pas une coupure. Méthodes et limites : [`docs/mesures-reseau.md`](docs/mesures-reseau.md).
- **Aucun test lourd sans vous** : rien ne démarre tout seul ; le test de débit utilise par défaut le serveur public de
  Cloudflare (votre adresse IP lui est visible, aucun résultat ne lui est envoyé) ou le vôtre, et des plafonds par sens et
  par jour bornent le volume ; le test de téléchargement réel annonce son volume.
- **Ouvert aux assistants** : avec ReefKit Tools, un assistant interroge le SardiPing qui tourne
  ([`docs/reefkit-tools.md`](docs/reefkit-tools.md)). Désactivable dans Paramètres → Assistants IA. Le connecteur côté
  ReefKit Tools n'est **pas encore** écrit : seule la partie application est livrée.

## Lancer depuis les sources

Prérequis : Windows 10/11 64 bits, Python 3.11 ou plus récent.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,audit]" -c requirements-tested.txt
.\.venv\Scripts\pythonw.exe -m sardiping
```

Sans environnement virtuel : `$env:PYTHONPATH = "src"; python -m sardiping`.

Options : `--version`, `--background` (démarre dans la zone de notification ; l'entrée de démarrage Windows le passe),
`--self-test [fichier]` (fichiers, police, TLS, ICMP local, stockage, fenêtres et API assistants, hors écran, dans un
dossier de données temporaire), `--api REQUETE REPONSE` (voir ReefKit Tools).

`SARDIPING_DATA_DIR` remplace le dossier de données (profil isolé, usage portable).

## Vérifications

```powershell
powershell -NoProfile -File scripts\check.ps1      # ruff, format, mypy, pytest (Qt hors écran)
powershell -NoProfile -File scripts\security.ps1   # pip check, bandit, pip-audit
```

Les tests n'envoient rien sur Internet (sondes simulées, serveur LibreSpeed local), n'écrivent pas dans le registre
réel et ne touchent pas au profil de l'utilisateur. Les deux tests qui exigent une vraie pile réseau Windows sont à
part : `python -m pytest -m windows_real -o addopts=""`.

## Windows : installeur et archive

```powershell
powershell -NoProfile -File scripts\build_windows.ps1
```

Produit dans `release\` : `SardiPing-vX.Y.Z-win64.zip` (`SardiPing.exe` à la racine), `SardiPing-vX.Y.Z-setup.exe`
(sans droits administrateur), `SHA256SUMS.txt` et les notes de version. Détails : [`docs/packaging.md`](docs/packaging.md).

## Documentation

[`docs/usage.md`](docs/usage.md) · [`docs/specification.md`](docs/specification.md) ·
[`docs/architecture.md`](docs/architecture.md) · [`docs/mesures-reseau.md`](docs/mesures-reseau.md) ·
[`docs/reefkit-tools.md`](docs/reefkit-tools.md) · [`docs/packaging.md`](docs/packaging.md) ·
[`docs/tests-manuels.md`](docs/tests-manuels.md) · [`ASSETS.md`](ASSETS.md) ·
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) · [`CHANGELOG.md`](CHANGELOG.md)

## Licence

Code sous licence MIT ; illustrations (logo et mascotte, icônes et fonds ReefKit) tous droits réservés ; police
Chakra Petch sous SIL OFL 1.1. Voir [`LICENSE`](LICENSE).
