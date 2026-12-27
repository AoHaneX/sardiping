# Composants tiers

Le code de SardiPing est distribué sous licence MIT ; ses illustrations (logo et mascotte, icônes et fonds ReefKit)
sont réservées (voir [`LICENSE`](LICENSE), livré sous le nom `LICENSE.txt` à côté de `SardiPing.exe`, et
[`ASSETS.md`](ASSETS.md)).

La version Windows autonome (installeur et archive portable) redistribue les composants ci-dessous, chacun sous sa
propre licence. Leurs textes complets sont livrés dans le dossier `licenses\` de l'application installée ou
décompressée ; `scripts\build_windows.ps1` le construit à partir des paquets réellement embarqués.

| Composant | Version | Licence | Emplacement dans la build | Texte complet |
|---|---|---|---|---|
| Qt (QtCore, QtGui, QtWidgets, QtNetwork, QtSvg, greffons) | 6.12.1 | GNU LGPL v3 | `_internal\PySide6\Qt6*.dll`, `plugins\` | `licenses\LGPL-3.0.txt`, `licenses\GPL-3.0.txt` |
| Greffon d'image WebP de Qt (`qwebp`, libwebp) | celui de Qt 6.12.1 | LGPL v3 (greffon), BSD 3 clauses (libwebp) | `_internal\PySide6\plugins\imageformats\` | `licenses\LGPL-3.0.txt` ; libwebp : <https://chromium.googlesource.com/webm/libwebp/+/refs/heads/main/COPYING> |
| PySide6-Essentials, Shiboken6 | 6.12.1 | GNU LGPL v3 | `_internal\PySide6\`, `_internal\shiboken6\` | `licenses\LGPL-3.0.txt`, `licenses\GPL-3.0.txt` |
| Python (interpréteur et bibliothèque standard), avec SQLite, OpenSSL, zlib… | 3.13 | PSF License Version 2, plus les licences de ces composants | `_internal\python313.dll`, `*.pyd`, `base_library.zip` | `licenses\Python-LICENSE.txt` |
| Chargeur de PyInstaller (bootloader) | 6.22.3 | GPL v2 ou ultérieure, avec exception autorisant la distribution de programmes construits | `SardiPing.exe` | `licenses\PyInstaller-COPYING.txt` |
| psutil (compteurs et cartes réseau) | 7.2.2 | BSD 3 clauses | `_internal\psutil\` | `licenses\psutil-LICENSE.txt` |
| httpx (requêtes HTTPS et téléchargements) | 0.29.0 | BSD 3 clauses | `SardiPing.exe` (modules Python) | `licenses\httpx-LICENSE.txt` |
| httpcore | 1.0.9 | BSD 3 clauses | `SardiPing.exe` (modules Python) | `licenses\httpcore-LICENSE.txt` |
| h11 | 0.16.0 | MIT | `SardiPing.exe` (modules Python) | `licenses\h11-LICENSE.txt` |
| anyio | 4.16.0 | MIT | `SardiPing.exe` (modules Python) | `licenses\anyio-LICENSE.txt` |
| typing_extensions | 4.16.0 | PSF License 2.0 | `SardiPing.exe` (modules Python) | `licenses\typing_extensions-LICENSE.txt` |
| idna | 3.22 | BSD 3 clauses | `SardiPing.exe` (modules Python) | `licenses\idna-LICENSE.txt` |
| certifi (certificats racine de Mozilla, `cacert.pem`) | 2026.11.20 | MPL 2.0 | `_internal\certifi\` | `licenses\certifi-LICENSE.txt` ; code source : <https://github.com/certifi/python-certifi> (fichier distribué sans modification) |
| Police Chakra Petch Bold | — | SIL Open Font License 1.1 | `_internal\sardiping\assets\fonts\` | `licenses\ChakraPetch-OFL.txt` |
| Microsoft Visual C++ Runtime | 14.x | Microsoft Distributable Code | `_internal\VCRUNTIME140*.dll`, `_internal\PySide6\MSVCP140*.dll` | Conditions rappelées dans `licenses\Python-LICENSE.txt` |

## Ce qui n'est pas embarqué

- **Cloudflare.** Le serveur de test par défaut est le point d'accès public `speed.cloudflare.com` (`__down`, `__up`),
  que le test de vitesse de Cloudflare (bibliothèque MIT `cloudflare/speedtest`) utilise lui-même. SardiPing ne contient
  ni n'exécute aucun code de Cloudflare et ne lui envoie aucun résultat ; Cloudflare voit l'adresse IP du test.
- **LibreSpeed.** SardiPing ne contient aucun code de LibreSpeed. Ses tests de débit sont un client natif du protocole HTTP
  du serveur LibreSpeed (`empty.php`, `garbage.php`), écrit pour SardiPing. Les clients en ligne de commande
  `librespeed-cli` et `speedtest-go` sont sous LGPL v3 et `librespeed-cli` envoie par défaut des résultats à
  librespeed.org : c'est pourquoi ils n'ont pas été embarqués. SardiPing n'appelle jamais `telemetry.php`. Voir
  [`docs/mesures-reseau.md`](docs/mesures-reseau.md).
- **Pillow** ne sert qu'à fabriquer l'icône de `SardiPing.exe` et les icônes dérivées du logo pendant le développement.
- La sonde ICMP utilise l'API Windows IP Helper (`iphlpapi.dll`), fournie par le système.

Qt est lié dynamiquement (DLL séparées) : un utilisateur peut les remplacer par une version modifiée de la même
bibliothèque, comme l'exige la LGPL v3. Le code source de Qt et de PySide6 est disponible sur <https://code.qt.io/> et
<https://pypi.org/project/PySide6-Essentials/>.
