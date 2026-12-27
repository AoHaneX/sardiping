# Changelog

## 1.0.0

Première version : surveillance locale de la connexion, tests à la demande, diagnostic prudent et pilotage par les
assistants (côté application seulement).

- Moteur indépendant des fenêtres : sonde ICMP (IP Helper, sans droits administrateur) avec repli TCP, DNS, HTTPS,
  routeur ; latence, gigue, pertes sur 60 sondes, débit utilisé par l'interface, détection de coupure en plusieurs
  preuves (jamais sur une sonde isolée), ralentissements, reprise après veille sans fausse coupure.
- Fenêtre compacte : six modules parmi vingt-trois (surveillance, actions, statistiques), glisser-déposer, fenêtre de choix avec aperçus par catégorie (grand « + » pour un emplacement vide),
  évolution en temps réel repliable, premier plan, position mémorisée, zone de notification, disposition par défaut (cinq modules :
  état, latence/ping, pertes, coupures du jour, speedtest complet) ; **le survol d'un module** donne son nom et, en une ou deux
  lignes, ce qu'il représente pour quelqu'un qui n'est pas expert ; les latences s'appellent « Latence/Ping ».
- Fenêtre complète : Dashboard, Tests de débit, Diagnostic, Historique (graphiques, pannes, export CSV/JSON),
  Applications (reçu et envoyé par programme sur 24 h, 7 j ou 30 j d'après le compteur de Windows, sans droits
  administrateur ; **vue « En direct »** : débit de chaque programme à la seconde, par la trace noyau de Windows, avec le
  consentement de Windows à chaque activation, programmes qui restent dans la liste ; **enregistrement** sur une durée choisie
  (1 minute à 7 jours) avec résumé : données utilisées, débit moyen, ping moyen, et en mode détaillé la part de chaque programme et le pic ;
  pourcentage d'utilisation de chaque programme ; connexions ouvertes en direct ; **« Consommation totale »** en haut : ce que toute
  la connexion a reçu et envoyé sur 24 heures, 7 et 30 jours, d'après le compteur de Windows, sans droits (aussi pour les
  assistants : opération `network.volume`, période libre jusqu'à 60 jours) ; **enregistrement
  « total seulement »** (par défaut) : sans autorisation, il continue même si SardiPing est fermé),
  Paramètres.
- Unité principale des débits (Mb/s ou Mo/s) réglable dans Paramètres → Affichage et respectée partout : modules, tuiles
  et progression des tests, graphiques, historique, notifications, page Applications.
- Tests de débit (clients natifs : serveur de Cloudflare par défaut, ou le vôtre au protocole LibreSpeed ; TLS vérifié,
  aucun résultat envoyé) et test de téléchargement réel, annulables, plafonnés par sens et par jour. Le dernier résultat
  s'affiche en tuiles (descendant, montant, pic, latence, gigue), chacune avec une bulle « ? » où la mascotte explique la mesure.
- Diagnostic : carte réseau, routeur, DNS, HTTPS, pertes ; verdict « probable ».
- Stockage SQLite (migrations, reprise après arrêt brutal, rétention réglable, agrégation horaire).
- Instance unique, `--background`, démarrage avec Windows (désactivé par défaut, sans droits administrateur).
- ReefKit Tools : `SardiPing.exe --api`, canal local réservé à l'utilisateur, marqueur `assets/agent.json`, quatorze
  opérations de lecture et de test (docs/reefkit-tools.md), désactivables dans Paramètres → Assistants IA.
- Logo et mascotte de SardiPing (sardine pixel-art fournie par l'auteur) : icône de l'application, de la zone de notification,
  des fenêtres et de l'installeur, mascotte de la fenêtre complète ; **un clic sur la mascotte** (en bas à gauche de la fenêtre
  complète) lance une courte animation : le poisson sort du compteur, apparaît et disparaît à quatre endroits de la fenêtre avec
  des ondes de chaque côté, puis revient et le logo se reforme.
- Fenêtres sans cadre natif, avec la barre de titre commune de ReefKit (ancre vers le tableau de bord, épingle, options, réduire, fermer ; double-clic sur
  la barre de la fenêtre compacte : fenêtre complète ; coin de la fenêtre complète : redimensionner). L'épingle « toujours au premier plan »
  existe sur les deux fenêtres, chacune avec son propre réglage (seulement dans la barre de titre ou le menu des options : plus dans Paramètres).
- Page **Modules** de la fenêtre complète (sous Tests de débit, `Ctrl+3`) : les vingt-trois modules de la fenêtre compacte d'un coup, par
  catégorie, avec les valeurs du moment ; ceux qui sont déjà dans la fenêtre compacte sont encadrés ; un clic sur une action la lance.
  Les raccourcis suivants se décalent (`Ctrl+4` Diagnostic … `Ctrl+7` Paramètres).
- Diagnostic → **« Réparer la connexion »** : redémarrer une carte réseau (Ethernet, Wi-Fi…) sans ouvrir les paramètres de
  Windows ; une carte désactivée est rallumée, puis SardiPing attend son retour (30 s au plus ; celui des cartes qui étaient connectées, s'il y en a plusieurs) et dit si elle a retrouvé une
  liaison. Sans réponse de Windows au bout de 2 minutes : « délai dépassé » ; une seule réparation à la fois (« déjà en cours »). Trois modules, dans leur propre catégorie **« Redémarrage »** (sous Statistiques, pour ne pas les confondre avec les tests), font de même d'un clic, depuis la fenêtre compacte ou la page Modules : **Redémarrer
  Ethernet**, **Redémarrer Wi-Fi** et **Tout redémarrer**. Windows demande l'autorisation administrateur à chaque fois ; rien
  n'est modifié sans elle. Réservé à la fenêtre : les assistants n'y ont pas accès.
- Fiabilité : tableau de bord de la fenêtre complète à jour en direct ; purge et agrégation de l'historique une fois par jour
  (la panne en cours n'est jamais effacée) ; coupure de l'interface confirmée par plusieurs lectures distinctes ; disponibilité
  juste quand la carte est débranchée ; un seul événement « reprise » après la veille ; base endommagée signalée dans
  l'historique ; HTTPS compté « bon » seulement pour un code 2xx ; test de débit ou de téléchargement interrompu avec un message
  clair si le serveur est trop lent ; dernier résultat identique avant et après un redémarrage ; réseaux Wi-Fi rejoints après
  la première lecture pris en compte dans Applications.
- Installeur par utilisateur seulement (aucune demande d'élévation) ; licences des dépendances vérifiées à la construction ;
  une deuxième ouverture de SardiPing réveille toujours la première fenêtre.
