# Utilisation

## Premier lancement

SardiPing ouvre sa **fenêtre compacte** et commence à surveiller tout de suite : aucun réglage n'est nécessaire pour la
latence, la gigue, les pertes, le débit utilisé et les coupures. Rien n'est envoyé hors de ces mesures
([méthodes et limites](mesures-reseau.md)).

## Fenêtre compacte

- **Barre de titre** ReefKit (pas de cadre Windows) : logo et nom, puis l'**ancre** (ouvre le tableau de bord de la fenêtre complète), l'**épingle** (toujours au premier plan),
  les **options** (engrenage), **réduire** et **fermer**. Glissez la barre pour déplacer la fenêtre ; **double-clic** dessus : fenêtre complète.
- **État** en dessous (stable, dégradé, coupure…), puis l'**interface** surveillée (« auto » suit la route par défaut de
  Windows).
- **Six modules** : cliquez sur un module d'action pour le lancer ; **⋯** (ou clic droit, touche Menu) ouvre la **fenêtre de
  choix** : les vingt-trois modules en aperçu, rangés en quatre catégories (Surveillance, Actions, Statistiques, Redémarrage), avec leur valeur
  de maintenant ; un clic sur l'aperçu le place dans l'emplacement (le module actuel est encadré ; « Vider l'emplacement »
  le retire). Un **emplacement vide** est un grand **+** : un clic ouvre la même fenêtre. **Glissez-déposez** pour réordonner ;
  `Ctrl` + flèches au clavier. L'état de la connexion s'y lit en un mot (« Stable », « Dégradée », « Coupée »…) ; la phrase
  entière est dans l'infobulle. **Survolez un module** (dans la fenêtre ou dans la fenêtre de choix) : l'infobulle donne son nom
  et, en une ou deux lignes, ce qu'il représente pour quelqu'un qui n'est pas expert (par exemple « Latence/Ping » : le temps
  d'aller-retour d'un message vers Internet).
- **Évolution en temps réel** : la flèche en bas déplie un graphique (latence, descendant, montant, pertes, coupures).
  Replié par défaut ; la fenêtre grandit sans jamais dépasser l'écran.
- **Menu des options** (l'engrenage) : ouvrir la fenêtre complète, toujours au premier plan, mémoriser la position, réduire
  dans la zone de notification, afficher/masquer l'interface et l'évolution, **rétablir la disposition par défaut**,
  Paramètres, quitter.

## Fenêtre complète

`Ctrl+1` Dashboard · `Ctrl+2` Tests de débit · `Ctrl+3` Modules · `Ctrl+4` Diagnostic · `Ctrl+5` Historique · `Ctrl+6` Applications · `Ctrl+7` Paramètres. Même barre
de titre que la compacte, épingle comprise (chaque fenêtre a la sienne ; double-clic : agrandir ; coin en bas à droite : redimensionner). La fermer la masque ; pour arrêter SardiPing, utilisez « Quitter » dans la zone de notification ou le menu.

## Faire un test de débit

**Tests de débit** ou un module d'action lancent un test complet, descendant ou montant, tout de suite : par défaut, le
serveur est celui de Cloudflare (`speed.cloudflare.com`). Il voit l'adresse IP du test, comme tout serveur de test ;
SardiPing ne lui envoie aucun résultat. Pour utiliser le vôtre à la place, ajoutez dans **Paramètres → Tests de débit**
l'adresse d'un serveur [LibreSpeed](https://github.com/librespeed/speedtest) que vous êtes autorisé à utiliser (le
vôtre, celui de votre organisation, ou un serveur public dont vous avez lu les conditions) ; HTTPS est exigé, sauf
`localhost` ou HTTP explicitement autorisé pour un serveur de confiance de votre réseau. Le sélecteur « Serveur » de la
page Tests de débit permet de revenir à Cloudflare. Un test s'annule à tout moment et s'arrête de lui-même au volume
maximal.

Le **dernier résultat** s'affiche en tuiles : descendant, montant, pic, latence et gigue (une tuile n'apparaît que si le test
l'a mesurée), puis le volume que le test a fait passer et les avertissements. Chaque tuile, le volume et le sélecteur de
serveur ont une petite bulle **?** : un clic ouvre une bulle de dialogue où la mascotte explique la mesure ; un clic
ailleurs ou `Échap` la ferme (au clavier : `Tab` jusqu'au « ? », puis `Entrée`).

Un clic sur la **mascotte** en bas à gauche de la fenêtre complète lance une petite animation de cinq secondes (le poisson sort du
compteur et se montre à quatre endroits de la fenêtre) ; elle ne bloque aucun clic et s'arrête si la fenêtre est redimensionnée ou fermée.

Le **téléchargement réel** mesure ce que vous obtenez en téléchargeant vraiment : il annonce le volume avant de démarrer,
n'enregistre aucun fichier, et respecte les plafonds par sens (test de débit), par test (téléchargement) et par jour.
Avec le serveur de Cloudflare il est limité à 99 Mo ; pour plus, saisissez l'adresse d'un fichier ou utilisez votre
serveur.

## Applications : qui consomme le réseau

La page **Applications** (`Ctrl+6`) classe les programmes par ce qu'ils prennent de la connexion, comme l'onglet Réseau du
Gestionnaire des tâches mais sans l'ouvrir.

En haut, **Consommation totale** donne ce que **toute la connexion** a reçu (↓) et envoyé (↑) sur **24 heures, 7 jours et
30 jours**. Aucun droit particulier : c'est le compteur de Windows (Paramètres > Réseau > Utilisation des données), qui compte
aussi quand SardiPing est fermé. La première lecture prend une dizaine de secondes, ensuite deux ou trois ; le chiffre est
relu toutes les deux minutes tant que la page est affichée. Les tunnels VPN (Tailscale…) ne sont pas comptés une seconde fois ;
le trafic du réseau local l'est, comme dans Windows.

Sous le total, cinq vues pour le détail par programme :

- **24 heures, 7 jours, 30 jours** : ce que chaque programme a reçu (↓) et envoyé (↑), d'après le compteur de données de
  Windows. Aucun droit particulier ; la première lecture prend une trentaine de secondes, ensuite quelques secondes ; Windows
  ne met ce compteur à jour qu'environ toutes les heures (il dit qui a consommé, pas qui consomme à la seconde).
- **En direct** : le débit de chaque programme à la seconde (moyenne des trois dernières secondes), les plus gourmands en
  tête. Windows réserve cette mesure aux administrateurs : le bouton **Activer le direct** fait apparaître la fenêtre de
  consentement de Windows, **à chaque activation** ; SardiPing ne garde aucun droit ensuite et n'enregistre rien. Le direct
  s'arrête un peu après avoir quitté la vue (une minute) ou la page. Le trafic de l'ordinateur vers lui-même n'est pas compté.
  Un programme qui a affiché du trafic **reste dans la liste** tant que le direct est actif, même s'il retombe à 0 %.
- **Enregistrement** : vous choisissez une durée (de 1 minute à 7 jours ; 15 min, 1 h, 4 h, 12 h, 24 h en un clic) et un
  mode. Une barre de progression et le temps restant s'affichent ; **Arrêter maintenant** termine plus tôt. À la fin
  (notification comprise), le résumé donne les **données utilisées** (Go ou Mo, reçues et envoyées), le **débit moyen** et le
  **ping moyen** (maximum, pertes, disponibilité, coupures). Le dernier résumé est gardé et réaffiché à la prochaine ouverture.
  - **Total seulement** (par défaut) : le volume de toute la connexion, lu dans le compteur de Windows entre le début et la
    fin. **Aucune autorisation** à donner. L'enregistrement **continue même si vous fermez SardiPing** (ou redémarrez
    l'ordinateur) : à la réouverture, il se termine à l'heure prévue. Windows met son compteur à jour chaque minute et
    SardiPing attend environ 75 s après la fin avant de le lire : sous 5 minutes, le total est approximatif. Pas de détail par
    programme ni de pic.
  - **Détaillé par programme** : mesure seconde par seconde avec le même accord de Windows que le direct (demandé une fois,
    au démarrage) ; le résumé ajoute le **pourcentage** de chaque programme et le **pic**. **SardiPing doit rester ouvert**
    pendant tout l'enregistrement (fenêtre fermée dans la zone de notification : c'est bon) ; l'ordinateur ne doit pas se
    mettre en veille.

Pendant la lecture des compteurs de Windows, une barre de chargement s'affiche sous les boutons.

La colonne **%** (infobulle : « Pourcentage d'utilisation ») donne la part de chaque programme dans l'ensemble du trafic de la
période (ou de l'instant, en direct) : 13 %, 4,6 %, « < 1 % » ; la barre la représente, et les parts de la liste complète
font 100 %. La colonne **Connexions**
(nombre de connexions ouvertes par programme) est en direct dans toutes les vues.

## Unité des débits

**Paramètres → Affichage → Unité principale des débits** : Mb/s (mégabits par seconde, l'unité des abonnements) ou Mo/s
(mégaoctets par seconde, huit fois moins). Elle s'applique à tous les débits affichés (modules, tuiles et progression des
tests, graphiques, historique, notifications, page Applications) ; l'autre unité reste donnée entre parenthèses ou en
légende. La vitesse de liaison de la carte réseau (ex. « 1000 Mb/s ») reste en Mb/s : c'est une caractéristique matérielle.

## Diagnostic

Un clic : vérification de la carte, du routeur, du DNS, du HTTPS et des pertes, puis une **cause probable** — jamais une
certitude, et sans test de débit.

**Réparer la connexion** (en bas de la page) : choisissez une carte réseau (Connecté, Déconnecté ou Désactivé) puis **Redémarrer**
(coupe puis rétablit la carte, quelques secondes ; une carte désactivée est rallumée). SardiPing attend ensuite le retour de la
carte (30 secondes au plus ; avec plusieurs cartes, de celles qui étaient connectées) et dit si elle a retrouvé une liaison. Windows demande à chaque fois l'autorisation administrateur ;
si vous la refusez, rien ne change ; sans réponse de Windows au bout de 2 minutes, le message dit « délai dépassé ». Une seule
réparation à la fois (une autre demande dit « déjà en cours »). La liste se met à jour à chaque ouverture de la page. Si Ethernet et Wi-Fi sont tous deux
connectés, redémarrer l'un ne coupe pas Internet : l'autre prend le relais.

Les mêmes réparations existent en **modules d'action** (fenêtre compacte, page Modules) : *Redémarrer Ethernet*, *Redémarrer Wi-Fi*
(chacun redémarre ou rallume les cartes de ce type) et *Tout redémarrer* (toutes les cartes réelles ; ni Bluetooth ni VPN).

## Historique et export

Pannes, ralentissements, retours, tests ; statistiques par période ; **Exporter en CSV / JSON**. La rétention est
réglable (Paramètres → Historique) ; au-delà du détail minute par minute, les données sont regroupées par heure.

## Zone de notification et démarrage

Fermer la fenêtre compacte la laisse tourner dans la zone de notification (réglable). **Démarrer avec Windows** est
décoché par défaut ; coché, SardiPing démarre en arrière-plan, sans droits administrateur. La désinstallation retire
l'entrée.

## Assistants IA

Avec ReefKit Tools, un assistant peut lire l'état de la connexion et lancer un diagnostic ou un test, dans les limites de
Paramètres → Assistants IA. Il ne peut modifier aucun réglage. Voir [`reefkit-tools.md`](reefkit-tools.md).

## Où sont mes données ?

`%LOCALAPPDATA%\BlueShrimp\SardiPing` : `sardiping.db` (historique et préférences) et le journal de diagnostic. Sans
télémétrie. La désinstallation propose de les supprimer ; elle les garde par défaut.
