# Architecture

```
src/sardiping/
  core/       logique pure, sans E/S ni Qt : Clock, LatencyWindow (latence, gigue, pertes), OutageTracker, Show (mascotshow.py :
              où est chaque élément de l'animation de la mascotte à l'instant t),
              ConnectionAnalyzer (state.py : preuves → état), TransferWatcher (ralentissements), TrafficMeter, unités
  models/     données validées : Settings (bornées au chargement), ModuleInfo / disposition, Snapshot, Server, Event…
  storage/    Database : SQLite WAL, migrations, minute → heure, export CSV / JSON, reprise après arrêt brutal
  services/   monitor.py   MonitorEngine : 3 fils, un verrou, snapshot() / drain_events() / series()
              probes.py    IcmpProber, TcpProber, DnsResolver (injectables)
              speedtest.py SpeedProvider + LibreSpeedClient / CloudflareClient (HTTP, natifs ; Cloudflare par défaut)
              download.py  test de téléchargement réel (un flux, rien écrit)
              appusage.py  consommation par application (compteur de Windows via PowerShell, connexions via psutil)
              netvolume.py total de la connexion (GetLocalUsage de Windows via PowerShell, sans droits), pour le panneau et le
                           mode « total seulement » de l'enregistrement
              recording.py Recording : (mode détaillé : totaux par programme, octets ajoutés chaque seconde, pic ; mode total : volume lu dans
                           Windows) sérialisé dans `last_recording` une fois fini, et `running_recording` pendant le mode total
              diagnostics.py run_diagnostic → Report (vérifications + cause probable)
              actions.py   ActionRunner : un test à la fois, Operation (id, progression), budgets
              api.py       SardiPingApi : le contrat de ReefKit Tools
  platform/   Windows seulement : icmp (IP Helper), netinfo (cartes, compteurs, passerelle, Wi-Fi), autostart (clé Run),
              single_instance, api_channel (QLocalServer), nettrace (trace noyau ETW, ctypes), live_channel (assistant élevé du
              direct : LiveServer côté application, run_helper côté administrateur), winevents (reprise de veille), winapi, detach
  ui/         Qt : theme, widgets (dont TitleBar et tool_button : barre de titre commune, fenêtres sans cadre), bridge (pont moteur → fenêtres), compact, full, tray, shell, charts, actions,
              errors, modules/ (catalogue, carte, grille), pages/ (dashboard, speed, diagnostic, history, apps, recording : panneau de l'enregistrement, settings)
  agent.py    SardiPing.exe --api
  app.py      assemblage, --self-test, arguments
```

## Règles de dépendance

- `core/`, `models/`, `storage/`, `services/` n'importent pas Qt. Qt n'apparaît que dans `ui/`, `platform/single_instance.py`,
  `platform/api_channel.py`, `platform/winevents.py` et `app.py` (imports différés).
- `ui/` lit le moteur **uniquement** par `Bridge` (un sondage à 1 s + signaux) ; aucune fenêtre ne mesure quoi que ce soit.
- Le temps passe par `Clock` ; les sondes, le fournisseur de débit, le registre et la base sont injectés : les tests
  pilotent le moteur pas à pas, avec une horloge et des sondes simulées.

## Un service, plusieurs fenêtres

`app.build_services()` crée **un** `MonitorEngine`, **un** `ActionRunner` et **une** `Database`. La fenêtre compacte, la
fenêtre complète, la zone de notification et l'API assistants les partagent. Replier ou déplier l'évolution, fermer ou
rouvrir une fenêtre ne recrée jamais un service. Un test actif met le moteur en mode « test » (le ralentissement qu'il
provoque lui-même n'est pas un incident).

## Fils d'exécution

Trois fils moteur (latence, débit, vérification approfondie ; un tick en retard est sauté, jamais rattrapé), un fil par
test actif (un seul à la fois), un fil du canal local pour l'API. L'état partagé est derrière un verrou ; les sondes
s'exécutent hors verrou. Les tests de débit et le diagnostic s'annulent par un `threading.Event` ; les écritures
dans la base passent par le moteur ou le runner, jamais par l'API directement.

## Stockage

Une ligne par minute (`aggregates`, bucket `m`) repliée en lignes horaires (`h`) après `detail_days` ; événements,
pannes, tests et réglages (`kv`) jusqu'à `history_days`. Une version de schéma plus récente refuse l'ouverture ; une base
illisible est renommée et remplacée (jamais supprimée). Les sondes individuelles ne sont jamais stockées.

## Erreurs

Boîte d'erreur du modèle ReefKit (`ui/errors.py`, identique, neuf parties peintes sur `error.png`) ; les erreurs de
surveillance en arrière-plan passent par `show_error(..., modal=False)` pour ne pas prendre le focus ; une coupure
Internet est un état affiché, jamais une boîte d'erreur.

## Ressources

Toutes embarquées dans `src/sardiping/assets/` (voir `ASSETS.md`) : aucun chemin vers `reef-design` ni vers une autre
application. `reef-ui` n'est pas une dépendance : les jetons de style et la feuille QSS sont copiés puis adaptés
(`ui/theme.py`).

## Composants ReefKit réutilisés (provenance)

| Élément | Source | Remarque |
|---|---|---|
| `ui/errors.py`, `assets/backgrounds/error.png` | modèle `Reef-App-Template` | octet pour octet |
| `paint_framed` (`ui/widgets.py`), polices, jetons | modèle / JellyTimer | adaptés |
| `WheelGuard`, thème QSS | JellyTimer | simplifiés (pas de scène animée) |
| `platform/{single_instance,winapi,winevents,autostart,detach,api_channel}.py`, `agent.py`, `diagnostics.py` | JellyTimer | noms remplacés ; `winevents` ne garde que la reprise de veille |
| `packaging/`, `scripts/`, `.github/workflows/`, `reefkit_release.py` | JellyTimer | noms, AppId, dépendances remplacés |
