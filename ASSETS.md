# Ressources graphiques de SardiPing

| Ressource | Fichiers | Origine | Licence |
|---|---|---|---|
| Logo et mascotte de SardiPing (sardine pixel-art) | `assets/branding/sardiping.webp` (2000 × 2000, source), `mascot.webp` (512 × 512), `icon-*.png`, `tray-*.png`, `icon.ico` | Fournis par l'auteur le 2026-12-26 (origine de création non précisée), compressés avec Shrimp'It (WebP, qualité 80, sans redimensionnement). Les autres fichiers en dérivent (`scripts/make_icons.py` : recadrage à la silhouette, toile carrée, réduction Lanczos, proportions conservées) | Tous droits réservés (voir `LICENSE`) |
| Animation de la mascotte (clic sur la mascotte de la fenêtre principale) | `assets/branding/show/fish.png`, `wave.png`, `gauge.png` | Fournis par l'auteur le 2026-12-27 (le poisson, l'onde, le GIF du compteur de 30 images), réduits à une image par case du dessin (poisson 38 × 32, onde 5 × 18, compteur 120 × 120 sur 30 images, fond noir retiré) et compressés avec Shrimp'It (PNG, qualité 80). L'onde de gauche est le miroir de celle de droite | Tous droits réservés (voir `LICENSE`) |
| Fond marin des deux fenêtres | `assets/backgrounds/seascape.webp` (1216 × 829, rapport 22:15) | Fourni par l'auteur le 2026-12-27 (origine de création non précisée), compressé avec Shrimp'It (WebP, qualité 80, 66 → 32 Ko, sans redimensionnement). Remplace la copie du fond de JellyTimer utilisée jusqu'alors | Tous droits réservés (voir `LICENSE`) |
| Fond des fenêtres d'erreur | `assets/backgrounds/error.png` | Copie octet pour octet du fond du modèle d'application ReefKit (`templates/Reef-App-Template`), identique dans JellyTimer, OctoTap, PufferPop | Tous droits réservés |
| Coche, Réglages | `assets/icons/check.png`, `settings.png` | Ressources officielles de ReefKit, copies octet pour octet, identiques dans les autres applications | Tous droits réservés |
| Boutons de la barre de titre | `assets/icons/pin.png`, `close.png`, `minimize.png` | Ressources ReefKit, copies octet pour octet (CoralPick, JellyTimer, PufferPop…) | Tous droits réservés |
| Flèches des graphiques et du panneau | `assets/icons/arrow-up.png`, `arrow-down.png` | Ressources ReefKit, copies octet pour octet (JellyTimer, PufferPop, CuttleGIF) | Tous droits réservés |
| Police Chakra Petch Bold | `assets/fonts/chakra-petch-bold.ttf` | Projet Chakra Petch (Cadson Demak), copie du modèle | SIL Open Font License 1.1 (`assets/licenses/chakra-petch-OFL.txt`) |
| Jetons de style Reef | `assets/design/design-tokens.json` | Copie des jetons du système de design Reef (identique dans JellyTimer, SquidLink, Narwhave, Claminder) | Tous droits réservés |

La vérification par empreinte SHA-256 de ces copies a été faite le 2026-12-26 contre les autres applications du dépôt
ReefKit. Les copies ne sont pas reliées à leur source : une évolution du design ne les met pas à jour toute seule.

## À créer ou remplacer

- Variantes de la mascotte (état coupure, veille…) si souhaité : emplacements `assets/branding/` à ajouter. Toute image
  fournie est d'abord compressée avec Shrimp'It.
- Un fond différent pour la fenêtre compacte, si souhaité : aujourd'hui la même image sert aux deux fenêtres (agrandie pour
  recouvrir la fenêtre, collée en haut, centrée, sous un voile bleu nuit).
