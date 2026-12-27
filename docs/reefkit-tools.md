# SardiPing et ReefKit Tools

SardiPing se laisse interroger par un assistant (MCP) ou la ligne de commande **par le SardiPing qui tourne** : une
seule surveillance, une seule base, une seule file de tests. **État : la partie application est livrée ; le connecteur
côté ReefKit Tools n'est pas écrit** (voir la fin de ce document). Aucune intégration globale n'est donc à
considérer comme faite.

## Contrat (interface 1)

- Marqueur lu sans lancer l'application : `assets/agent.json` → `{"api": 1, "version": "1.0.0"}`.
- Appel : `SardiPing.exe --api DEMANDE.json REPONSE.json` (pas de console : des fichiers, comme JellyTimer).
  Demande : `{"api":1,"op":"domaine.action","args":{…},"start_app":false,"timeout_s":30}`. Réponse :
  `{"ok":true,"result":{…}}` ou `{"ok":false,"error":{"code","message","data"}}`.
- La demande est transmise à l'instance qui tourne par un canal local (`QLocalServer`, réservé à l'utilisateur
  courant, nom dérivé du dossier de données). Si SardiPing ne tourne pas : `not_running`, sauf `start_app: true`
  (démarrage en arrière-plan, détaché du processus appelant) ; `app.status` ne démarre jamais l'application et répond
  `running: false`.
- Codes d'erreur : `invalid_input`, `unknown_operation`, `incompatible`, `disabled` (assistants coupés), `forbidden`,
  `busy` (un test est déjà en cours), `budget`, `unavailable`, `not_running`, `app_unavailable`,
  `connection_error`, `internal`.

## Opérations et outils proposés

| Outil ReefKit Tools | Opération `--api` | Arguments | Effet |
|---|---|---|---|
| (registre) | `app.info` | — | nom, version, interface (répond même si les assistants sont coupés) |
| (registre) | `app.status` | — | en marche, pid, surveillance, test actif, limites, serveur de test utilisé |
| `get_network_status` | `network.status` | — | état, raisons, interface, latence, gigue, pertes, DNS, HTTPS, débit **utilisé** et dernier débit **mesuré** |
| `get_network_usage` | `network.usage` | `seconds` (10–3600, 60) | débit **utilisé** moyen et pic sur la fenêtre |
| `get_network_volume` | `network.volume` | `seconds` (60 s – 60 j, 1 j) **ou** `since`, et `until` (secondes epoch, maintenant) | octets reçus et envoyés par **toute la connexion** sur la période, lus dans le compteur de données de Windows (sans droits) ; `approximate` sous 5 minutes |
| `get_latency_stats` | `latency.stats` | `seconds` (10 s – 30 j) | moyenne, min, max, gigue, pertes (direct jusqu'à 1 h, historique au-delà) |
| `get_outage_history` | `outages.history` | `days` (1–365, 7), `limit` (1–200, 50) | pannes datées, durées, en cours ; `count` et `total_s` couvrent toute la période, `truncated` dit si la liste est plus courte |
| `get_speedtest_history` | `speedtest.history` | `days`, `limit`, `kind` | résultats **mesurés** |
| `get_connection_statistics` | `connection.statistics` | `days` (1 = aujourd'hui) | disponibilité, pannes, ralentissements, moyennes mesurées |
| `diagnose_connection` | `diagnose` | — | lance le diagnostic (léger) ; renvoie une opération |
| `run_speed_test` | `speedtest.run` | `kind` : `quick`, `full`, `down`, `up` | lance un test de débit (utilise des données) ; renvoie une opération |
| `run_download_test` | `download.run` | `size_mb` | téléchargement réel depuis le serveur **choisi** (Cloudflare par défaut, 99 Mo au plus avec lui) ; renvoie une opération |
| `get_test_result` | `test.result` | `operation` (sinon la dernière) | progression et résultat |
| `cancel_test` | `test.cancel` | `operation` | annule **son propre** test |

**`network.volume` est une lecture lente** (Windows PowerShell : une dizaine de secondes la première fois, ensuite une à deux) :
le canal la fait sur un autre fil, la fenêtre reste utilisable, et la réponse arrive d'un coup ; compter jusqu'à 30 s (le délai
par défaut de la demande). Pour « combien en une heure ? », un assistant note `now`/`until` d'une première réponse (ou l'heure),
puis redemande plus tard avec `since` : c'est le même chiffre que l'enregistrement « total seulement » de la page Applications.
Le compteur de Windows se met à jour chaque minute : la dernière minute peut manquer, et sous 5 minutes le chiffre est approximatif.
Les tunnels VPN ne sont pas comptés en double ; le trafic du réseau local l'est (voir `docs/mesures-reseau.md`).

**Opérations longues.** ReefKit Tools n'a pas de notion d'appel asynchrone : `diagnose`, `speedtest.run` et
`download.run` rendent tout de suite `{"id","state":"running","phase","fraction","poll_with":{"op":"test.result",…}}`,
l'assistant interroge `test.result` jusqu'à `done`, `failed` ou `cancelled`. Le test continue si l'assistant se
déconnecte.

## Garde-fous

- **Paramètres → Assistants IA** (activé par défaut, comme les autres applications ReefKit) : décoché, tout est refusé
  sauf `app.info`. « Tests actifs » décoché : `speedtest.run` et `download.run` sont refusés.
- Une demande explicite d'un assistant vaut autorisation de lancer le test, **dans** ses limites : volume maximal d'un
  test d'assistant (500 Mo, jamais au-dessus du budget par test), budget quotidien commun, un seul test à la fois.
- Un assistant **ne peut pas** : choisir une adresse de téléchargement (`url` est refusé), exécuter une commande, lire un
  fichier, modifier un réglage (dont ses propres autorisations), toucher à la configuration réseau de Windows, annuler
  un test lancé par l'utilisateur.
- Les réponses ne contiennent ni adresse IP publique, ni adresse MAC, ni adresse de la passerelle, ni nom de réseau Wi-Fi.
- Le débit est toujours étiqueté (`rate_kind`: `used` ou `measured`) ; les diagnostics sont « probables ».

## Ce qu'il reste à faire dans le dépôt ReefKit Tools (non fait, chantier séparé à valider)

Identifié par lecture du dépôt `ReefKit-Tools` et du connecteur JellyTimer, **sans rien y modifier** :

1. `connectors/sardiping.py` : connecteur sur le modèle de JellyTimer (lecture du marqueur `agent.json`, exécution de
   `SardiPing.exe --api`, mappage des outils ci-dessus, aucune opération longue bloquante : renvoyer l'opération et
   documenter le sondage de `get_test_result`).
2. `core/configuration.py` : `SardipingConfig` (chemin de l'exécutable, dossiers autorisés inutiles ici) et sa lecture ;
   `core/registry.py` : enregistrement et états (`installed`, `configured`, `disabled`…) ; `cli.py` : sous-commande.
3. Tests : `tests/fakes/fake_sardiping.py`, `tests/test_sardiping.py` ; les tests du registre vérifient des états exacts
   et seront à mettre à jour.
4. Documentation : connecteurs, MCP, CLI, architecture, `launcher-integration`, README, CHANGELOG.
5. Attention : l'arbre de travail de ReefKit Tools contient déjà des fichiers non suivis (connecteur JellyTimer en cours) :
   ne pas les copier sans les relire.
6. Côté ReefKit Launcher : la détection de SardiPing (`agent.json`) se fait par Tools ; rien à changer dans le lanceur
   tant que SardiPing n'est pas au catalogue.
