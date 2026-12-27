# Consignes de développement — SardiPing

- Application pour Windows 10/11 x64 (PySide6 Widgets, Python 3.11+) ; interface en français, code, identifiants,
  commentaires et docstrings en anglais. Le texte français est la clé de traduction (`i18n.tr`) : l'anglais viendra
  dans `CATALOGUES["en"]`.
- Lire `README.md`, `docs/specification.md`, `docs/architecture.md` et `docs/mesures-reseau.md` avant de coder.
- Couches : `core/` (logique pure : fenêtre de latence, pannes, état, débit, ralentissement), `models/` (données
  validées, sans Qt), `storage/` (SQLite), `services/` (moteur `monitor.py`, sondes, tests de débit, téléchargement réel,
  diagnostic, `actions.py` pour les opérations longues, `api.py` pour ReefKit Tools), `platform/` (Windows : ICMP IP
  Helper, cartes réseau, registre, instance unique, canal local), `ui/` (Qt). Rien hors `ui/` n'importe Qt, sauf
  `platform/single_instance.py`, `platform/api_channel.py`, `platform/winevents.py` et `app.py` (imports Qt différés).
- **Le moteur ne dépend d'aucune fenêtre** : fermer, réduire ou recréer une fenêtre ne coupe jamais une mesure. Un seul
  service réseau partagé par la fenêtre compacte, la fenêtre complète, l'API et la zone de notification.
- Le temps passe toujours par `Clock` (`SystemClock` en production, `FakeClock` en test) ; les durées se mesurent sur
  l'horloge monotone.
- Débit **utilisé** (compteurs de l'interface) et débit **mesuré** (test) restent deux notions distinctes, du modèle à
  l'affichage. Un diagnostic est probabiliste : jamais d'affirmation sur la panne d'un fournisseur.
- Une veille, une pause ou un arrêt de SardiPing n'est jamais compté comme une coupure.
- Aucun test actif (débit, téléchargement) ne démarre sans action explicite de l'utilisateur ou d'un assistant dans
  ses limites ; plafonds par sens et par jour dans les paramètres. Serveur de test par défaut : Cloudflare
  (`models/settings.py::DEFAULT_SERVER`, `CloudflareClient`) ; aucun résultat n'est envoyé nulle part ; les tests
  automatiques ne l'atteignent jamais (garde-fou dans `tests/conftest.py`).
- Erreurs : la boîte d'erreur du modèle (`ui/errors.py`, identique à celle du modèle ReefKit), jamais
  `QMessageBox.critical`. Une erreur d'arrière-plan n'ouvre pas de fenêtre modale (`modal=False`) ; une coupure
  Internet est un état, pas une erreur.
- Respecter le Reef Design System sans chemin vers lui en production : les ressources utilisées sont copiées dans
  `src/sardiping/assets/` avec leur provenance (`ASSETS.md`). Le logo et la mascotte sont ceux fournis par l'auteur
  (`assets/branding/sardiping.webp`) ; les icônes en dérivent (`scripts/make_icons.py`) : ne pas les redessiner ni les déformer.
- Les deux fenêtres sont sans cadre natif, avec la barre de titre commune de ReefKit (`ui/widgets.py` : `TitleBar`,
  `tool_button` ; icônes `pin`, `settings`, `minimize`, `close`) : ne pas remettre de bouton « accueil » ni de barre native.
- `services/api.py` est le contrat de ReefKit Tools, `API_VERSION` dans `assets/agent.json` : ne pas casser ses
  opérations sans mettre à jour `docs/reefkit-tools.md` (et la version de l'API si le contrat change). Un assistant agit
  **par le service qui tourne** : jamais d'écriture directe dans la base, jamais de commande, de fichier, d'adresse
  de téléchargement ou de réglage choisis par lui ; jamais d'adresse IP, MAC ou de nom Wi-Fi dans une réponse.
- Les tests n'envoient rien sur Internet et n'écrivent ni dans le registre réel ni dans le profil de l'utilisateur
  (`tests/conftest.py`). Les tests qui exigent une vraie pile Windows portent `@pytest.mark.windows_real`.
- `services/appusage.py` lit le compteur de Windows par Windows PowerShell 5.1 (chemin absolu, sans fenêtre, sans droits
  administrateur, rien de stocké). Le **direct** (`platform/nettrace.py`, `platform/live_channel.py`) exige les droits administrateur :
  assistant élevé démarré seulement par un clic et la fenêtre de consentement Windows, jamais au démarrage, sans tâche planifiée
  ni service ; il **n'accepte aucun ordre** (il envoie seulement) et ne fait rien d'autre que compter des octets ; ne rien lui
  faire lire ni écrire d'autre. Les tests ne demandent jamais l'élévation (`conftest.py` la refuse).
- Les débits affichés passent par `core/units.format_rate` (unité principale du réglage `rate_unit`) : ne pas écrire « Mb/s » ou
  « Mo/s » en dur pour une mesure (la vitesse de liaison matérielle reste en Mb/s).
- Ne pas ajouter de dépendance inutile ; vérifier licences et compatibilité Windows. `reef-ui` n'est pas une dépendance.
- Lancer `scripts/check.ps1` et `scripts/security.ps1` ; signaler explicitement les tests non exécutés. Un correctif de
  bogue s'accompagne d'un test de non-régression.
- Après chaque chantier, une note « fait / pas fait » dans `docs/chantiers/`.
- Ne pas modifier les dépôts d'autres applications (ni ReefKit Tools, ni le catalogue) sans demande explicite. Ne rien
  publier (dépôt distant, tag, release) sans validation.
- Commits : `feat|fix|chore: phrase` en anglais, sans mention d'outil d'IA ni trailer `Co-Authored-By`.
