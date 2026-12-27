# Empaquetage et publication

## Fabriquer les livrables

```powershell
powershell -NoProfile -File scripts\build_windows.ps1
```

Le script crée `.venv` au besoin, installe les dépendances aux versions de `requirements-tested.txt`, puis :

1. vérifie la version (`src/sardiping/__init__.py`, et le tag si `-Tag vX.Y.Z`) ;
2. construit un dossier avec PyInstaller (`packaging/sardiping.spec`, sans console, icône tirée des PNG) ;
3. y copie `LICENSE.txt`, `THIRD_PARTY_NOTICES.md`, `ASSETS.md` et les textes de licence des composants embarqués
   (`packaging/collect_licenses.py`) ;
4. crée `SardiPing-vX.Y.Z-win64.zip` (`SardiPing.exe` à la racine), le décompresse dans un dossier à espace et accent et y
   lance `--self-test` **sans Python dans le PATH** ;
5. compile `SardiPing-vX.Y.Z-setup.exe` (Inno Setup 6, `packaging/sardiping.iss`) ; `-SkipInstaller` l'omet ;
6. écrit `SHA256SUMS.txt` et `release-notes.md` (section de `CHANGELOG.md`), puis démarre l'interface depuis l'archive
   décompressée, dans un profil bac à sable (`packaging/reefkit_release.py smoke`).

Résultat dans `release\` (ignoré par Git).

## Installeur

Par utilisateur seulement, sans droits administrateur (pas d'installation « tous les utilisateurs » : la désinstallation retire la clé et les données du compte courant), éditeur **AoHane**, raccourcis
avec l'identité `BlueShrimp.SardiPing`. `AppId` ne change **jamais** (Windows s'en sert pour les mises à jour). La mise à
jour remplace `_internal\` ; les données de `%LOCALAPPDATA%\BlueShrimp\SardiPing` sont conservées. La désinstallation
retire toujours la valeur de démarrage `Run\SardiPing` et propose (réponse « Non » par défaut, jamais en mode silencieux)
de supprimer les données.

## Intégration continue

- `.github/workflows/checks.yml` : Ruff, format, mypy, pytest et `--self-test` sur Windows, à chaque push et pull request.
- `.github/workflows/release.yml` : sur un tag `vX.Y.Z` (ou une pull request qui touche l'empaquetage) : tests,
  contrôles de sécurité, build, vérification de `SHA256SUMS.txt`, installation silencieuse dans un dossier à espace,
  `--self-test` de la copie installée, désinstallation, puis **brouillon** de release (publication manuelle).
  Actions épinglées par empreinte, `persist-credentials: false`.

## Convention de release ReefKit (convention 1)

Tag `vMAJOR.MINOR.PATCH` égal à la version du code ; `SardiPing-vX.Y.Z-win64.zip`, `SardiPing-vX.Y.Z-setup.exe`,
`SHA256SUMS.txt` (`<sha256 minuscule>␣␣<fichier>`, LF), notes Markdown. Le fichier `packaging/reefkit_release.py` est
identique dans toutes les applications ; ce qui change est dans `packaging/release.json`.

## Informations pour le futur catalogue du ReefKit Launcher (rien n'est publié ni modifié)

| Champ | Valeur |
|---|---|
| Identifiant | `sardiping` |
| Nom affiché | SardiPing |
| Dépôt | `AoHaneX/sardiping` (à créer, **non créé**) |
| Exécutable | `SardiPing.exe` |
| Archive / installeur | `SardiPing-v1.0.0-win64.zip` / `SardiPing-v1.0.0-setup.exe` |
| Somme de contrôle | `SHA256SUMS.txt` de la release |
| Marqueur assistants | `src/sardiping/assets/agent.json` (`api` 1) → `_internal\sardiping\assets\agent.json` |
| Données utilisateur | `%LOCALAPPDATA%\BlueShrimp\SardiPing` ; valeur `Run\SardiPing` |
| Version | 1.0.0 (publication seulement après validation explicite : dépôt, tag, release, puis `availableVersion` du catalogue) |

Ordre à suivre le moment venu : valider ce chantier → créer le dépôt distant → pousser (un commit « chore: Initial commit »)
→ vérifier la CI → tag `v1.0.0` → relire le brouillon → publier → mettre à jour le catalogue (dépôt `reefkit-catalog`,
signature) → connecteur ReefKit Tools (`docs/reefkit-tools.md`).
