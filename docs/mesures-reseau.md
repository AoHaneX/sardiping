# Méthodes de mesure et limites

Ce que SardiPing mesure, comment, et ce qu'il ne peut pas dire. Les seuils par défaut sont réglables
(Paramètres → Seuils d'alerte).

## Ce qui est mesuré en continu (sans rien consommer de notable)

| Mesure | Méthode | Limites |
|---|---|---|
| **Latence** | Une sonde ICMP par seconde vers la première destination de la liste (1.1.1.1 par défaut), via l'API Windows IP Helper (`IcmpSendEcho`, sans droits administrateur). Durée mesurée sur l'horloge monotone autour de l'appel. Repli sur une connexion TCP (1.1.1.1:443, 8.8.8.8:443) si l'ICMP est filtré, signalé dans l'interface. | IPv4 seulement. Une sonde ICMP mesure le trajet jusqu'à la destination, pas « la connexion » en général ; la latence TCP inclut l'établissement de la connexion. La précision est de l'ordre de la milliseconde. |
| **Gigue** | Moyenne des écarts absolus entre sondes **consécutives** ayant reçu une réponse. Au moins 3 écarts, sinon « — ». | Ce n'est pas la gigue RFC 3550 (moyenne glissante exponentielle) ; elle est plus réactive et plus simple à expliquer. |
| **Pertes** | Part des sondes sans réponse sur les 60 dernières (≈ 1 minute). | Une perte isolée est normale sur Internet : seul un taux soutenu au-dessus du seuil (5 % par défaut) est signalé. Une fenêtre de 60 sondes donne une résolution de 1,7 %. |
| **Débit utilisé** | Écart des compteurs d'octets de l'interface surveillée (psutil) divisé par le temps écoulé entre deux lectures. Il s'agit de **tout ce que le PC transfère**, pas seulement de SardiPing. | Ce n'est **pas** le débit disponible : une ligne de 500 Mb/s qui transfère 2 Mb/s affiche 2 Mb/s. Les compteurs comptent aussi le trafic local de l'interface et les en-têtes. Un compteur qui repart de zéro (carte réinitialisée) est ignoré, jamais compté en valeur négative. |
| **Routeur** | Réponse ICMP de la passerelle par défaut. | Beaucoup de routeurs ne répondent pas au ping : « ne répond pas » seul n'est pas une panne. L'adresse n'est jamais affichée dans les sorties pour assistants. |
| **DNS** | Résolution d'un nom (`www.msftconnecttest.com` par défaut) par le résolveur du système. | Le cache du système peut masquer une panne DNS pendant quelques minutes. |
| **HTTPS** | Requête `GET` vers `https://cp.cloudflare.com/generate_204` (réponse 204 attendue ; toute réponse 2xx est acceptée, une redirection est un échec), certificat vérifié. | Un portail captif ou un proxy d'entreprise peut répondre autre chose : l'interface le dit comme un échec HTTPS, pas comme une coupure. |
| **Wi-Fi** | Qualité du signal de l'interface sans fil (`netsh wlan`), sans afficher le nom du réseau. | Disponible seulement sur une carte Wi-Fi ; indicatif. |

## Coupures, ralentissements, veille

- Une **coupure** n'est déclarée qu'après plusieurs sondes consécutives sans réponse (3 par défaut) **et** deux
  vérifications approfondies consécutives où aucune destination externe ne répond (ICMP **ou** TCP : un ping filtré
  n'est pas une coupure). Une interface réseau tombée, confirmée deux fois, est un état distinct. Une sonde isolée n'a
  jamais cet effet, et chaque seuil a une marge de sortie pour éviter les allers-retours d'état.
- Un nom qui ne se résout plus alors que les adresses répondent est une panne **DNS** probable, pas une coupure.
- Après une coupure, l'état « reconnecté » est tenu 10 s avant de repasser à « stable ».
- La **veille**, la **pause** de la surveillance et l'**arrêt** de SardiPing ne comptent jamais comme une coupure : au
  réveil, les échecs de la période sont écartés et l'état repart de « inconnu ». Si SardiPing est arrêté brutalement,
  la coupure qui était ouverte est close au prochain démarrage.
- Un **ralentissement** est signalé quand la latence ou les pertes dépassent les seuils de façon soutenue, ou quand un
  transfert en cours chute fortement par rapport à sa vitesse récente.
- La **disponibilité** est calculée sur le temps réellement surveillé, pas sur 24 h : si SardiPing n'a tourné que 2 h, le
  pourcentage porte sur ces 2 h.

## Diagnostic

Le diagnostic enchaîne quelques vérifications (carte, routeur, DNS, HTTPS, destinations, pertes) et conclut par une
**cause probable**, jamais une certitude : « problème probable côté fournisseur d'accès » signifie que le réseau local
répond et que plusieurs destinations externes ne répondent pas ; SardiPing ne peut pas le prouver et ne l'affirme pas.
Causes possibles : aucune anomalie, interface, réseau local, accès Internet, DNS, HTTPS, dégradation, annulé. Aucun test
de débit n'est lancé par le diagnostic.

## Tests de débit

**Fournisseurs.** Le moteur parle à une abstraction (`SpeedProvider`) ; deux implémentations natives, qui font les mêmes
trois requêtes (latence, téléchargement, envoi) et se mesurent de la même façon :

- **Cloudflare** (serveur par défaut, `speed.cloudflare.com`) : `__down?bytes=N` pour la latence (`bytes=0`) et le
  téléchargement, `__up` pour l'envoi ;
- **LibreSpeed** (vos propres serveurs) : `empty.php` pour la latence et l'envoi, `garbage.php?ckSize=` pour le
  téléchargement.

**Étude de licence et de télémétrie (2026-12-26).**

- `librespeed-cli` et `speedtest-go` sont sous LGPL v3. Les embarquer imposerait de livrer leurs licences et de
  permettre leur remplacement ; ce n'est pas nécessaire ici.
- `librespeed-cli` envoie par défaut les résultats au serveur de librespeed.org (désactivable par
  `--telemetry-level disabled`). SardiPing n'envoie rien : il n'appelle **jamais** `telemetry.php`.
- Décision : aucun code LibreSpeed n'est embarqué, le protocole HTTP est réimplémenté (`services/speedtest.py`), la
  vérification TLS est active, le HTTPS est exigé (sauf boucle locale, ou HTTP explicitement autorisé pour un serveur de
  confiance sur un réseau privé).
- **Serveur par défaut : Cloudflare (décision du 2026-12-26, qui remplace « aucun serveur par défaut »).** Sans serveur
  ajouté dans Paramètres → Tests de débit, « Test complet » mesure tout de suite, contre `speed.cloudflare.com`. Ce sont
  les points d'accès publics que le test de Cloudflare utilise lui-même ; le script de Cloudflare n'est pas exécuté et
  SardiPing n'envoie **aucun résultat** à qui que ce soit. Cloudflare voit l'adresse IP du test et son volume, comme
  n'importe quel serveur de test ; aucune condition d'usage ni limite de débit n'est publiée pour ces points d'accès :
  le test ne démarre que sur demande, et les plafonds par sens et par jour bornent ce qu'il consomme. Un serveur
  ajouté par l'utilisateur passe avant : il est utilisé à la place tant que Cloudflare n'est pas choisi dans la page
  Tests de débit (sélecteur « Serveur »).
- **Limites des points d'accès Cloudflare** (vérifiées le 2026-12-26) : `__down` répond 403 à partir de 100 000 000 octets
  par requête (le test en enchaîne de 50 Mo ; le téléchargement réel est donc limité à 99 Mo avec ce serveur, et le
  résultat le signale) ; `__up` accepte un corps sans taille annoncée. Ces points d'accès ne sont pas un contrat :
  s'ils changent, le test échoue avec un message clair plutôt que d'inventer une mesure.
- Les tests automatiques ne contactent jamais Cloudflare : un garde-fou (`tests/conftest.py`) fait échouer tout test qui
  l'atteindrait. **Le protocole n'a été vérifié contre un serveur réel que pour Cloudflare** (essai du 2026-12-26 :
  latence 46 ms, descendant 115 Mb/s, montant 11 Mb/s sur la ligne du développeur) ; LibreSpeed ne l'a été que contre un
  faux serveur local (`tests/fakeserver.py`) : à essayer à la main (`docs/tests-manuels.md`).

**Déroulement.** Latence HTTP (première requête écartée), téléchargement en plusieurs connexions parallèles (4 par
défaut), envoi (3 par défaut), 10 s par phase. Le début de chaque phase (≈ 1,5 s au plus, 20 % de la durée sinon) est
écarté de la moyenne (montée en charge TCP). Chaque phase s'arrête aussi au volume maximal du test. L'annulation est
immédiate et rend la main sans bloquer l'interface.

**Limites.**

- La latence d'un test est une latence HTTP (aller-retour applicatif), plus grande que la latence ICMP de la
  surveillance : ne pas les comparer.
- Le débit mesuré dépend du serveur (distance, charge), de la carte, du Wi-Fi et de ce que fait le reste du PC. Il décrit
  *ce chemin, à cet instant*.
- L'envoi compte les octets remis au système : il peut surestimer un peu (tampon d'envoi du système) sur une phase très
  courte.
- Un résultat trop court pour exclure la montée en charge est affiché avec l'avertissement « Mesure trop courte ».
- Un test qui ne reçoit aucune donnée est un **échec** : aucune valeur n'est affichée.
- Un seul test à la fois ; un test lancé par un assistant ne peut pas annuler celui de l'utilisateur.

## Test de téléchargement réel

Un seul flux HTTPS depuis le serveur choisi, pour un volume choisi ; il s'arrête exactement au volume demandé,
n'écrit **aucun fichier** (les octets sont comptés puis jetés), refuse les redirections, désactive la compression, et
donne débit moyen, pic et avertissements. Le volume est **annoncé avant** le lancement. Plafonds : par sens pour un test
de débit (`download_budget_mb`, 1 000 Mo par défaut : un test complet peut donc déplacer 1 000 Mo dans chaque sens, pour
qu'une ligne rapide mesure aussi l'envoi), au total pour un téléchargement réel, et par jour pour l'ensemble des tests
actifs (`daily_budget_mb`, 5 000 Mo ; un test complet n'en prend jamais plus que ce qu'il en reste).
Les assistants sont de plus limités par `assistant_max_test_mb` (500 Mo **pour tout le test**, soit 250 Mo par sens pour un
test complet) et par la case « tests actifs ».

## Débit utilisé et débit disponible

Dans toute l'application, « utilisé » (compteurs, en direct) et « mesuré » (dernier test, daté) sont deux lignes
séparées, avec deux libellés. Un module « Débit montant » affiche l'utilisé ; « Dernier montant » affiche le
résultat du dernier test. Les sorties pour assistants portent `rate_kind: "used"` ou `"measured"`.

## Le total de la connexion

Le panneau « Consommation totale » (24 h, 7 j, 30 j) et l'enregistrement « Total seulement » lisent le compteur de données
de Windows (celui de Paramètres > Réseau > Utilisation des données), par `ConnectionProfile.GetLocalUsage(début, fin)`
dans Windows PowerShell 5.1 (`services/netvolume.py`). Rien n'est écrit sur le disque ni envoyé. Vérifié le 2026-12-27 :

- **Sans droits administrateur**, historique d'au moins 60 jours, et le compteur **continue quand SardiPing est fermé**, que
  l'ordinateur se met en veille ou redémarre.
- **Précision** : un téléchargement de 44,3 Mo en 3 minutes apparaît à 44,4 Mo dans le compteur de la carte ; l'écart avec les
  compteurs de la carte reste ≈ 1 %. Windows met le compteur à jour environ **chaque minute** : une plage de moins de
  5 minutes est approximative, d'où l'attente de 75 s avant la lecture finale d'un enregistrement.
- **Les seaux par heure et par jour** de `GetNetworkUsageAsync` sont trop bas (≈ 62 % de la carte sur 4 minutes, contre 80 %
  pour `GetLocalUsage`) : **non utilisés**, ce qui explique l'absence de graphique jour par jour.
- **Tunnels exclus** : Tailscale (type IANA 53) et les tunnels (131) reçoivent exactement les octets de la carte qui les porte ;
  les compter doublerait le total. Les types 24, 53 et 131 sont ignorés.
- **Un profil par réseau rencontré** (46 sur le poste d'essai, ≈ 0,2 s par lecture) : la première lecture cherche, sur 30 jours,
  les réseaux qui ont plus de 1 Mo (≈ 9 s), les suivantes (0,5 à 2 s) ne lisent que ceux-là et ceux qui sont connectés ; le
  nombre de profils est relu à chaque fois, et la recherche est refaite s'il change ou après 24 h.
- **Limites** : le total contient le trafic du réseau local ; Wi-Fi et point d'accès mobile suivent la même API mais n'ont pas
  été comparés ailleurs que sur le poste d'essai ; la lecture « jusqu'ici » d'un enregistrement n'est rafraîchie que tant que
  la page est affichée.

## Consommation par application

La page **Applications** lit le compteur d'utilisation réseau de Windows (`GetAttributedNetworkUsageAsync`, celui du
Gestionnaire des tâches > Historique des applications), par un appel à Windows PowerShell 5.1 sans fenêtre ; rien n'est
écrit sur le disque ni envoyé. Cela ne demande pas de droits administrateur, mais a trois limites :

- **Ce n'est pas du direct.** Windows ne vide ce compteur qu'environ toutes les heures : ces trois périodes disent qui a
  consommé la ligne, pas qui la sature à l'instant. Pour cela, voir « Le direct » plus bas.
- **Une lecture par profil réseau.** Windows garde un profil par réseau déjà rencontré (46 sur le poste d'essai) et chaque
  lecture coûte ≈ 0,5 s : la première lecture les parcourt tous sur 30 jours (≈ 40 s), garde ceux qui ont plus de 1 Mo,
  et les suivantes (≈ 2 à 4 s) ne lisent plus que ceux-là ; la liste est refaite une fois par jour.
- **Le nom vient de Windows** : chemin du programme (`chrome.exe`), identifiant d'application du Store, ou « Système et
  autres » quand Windows ne dit pas qui.

Le nombre de **connexions** est lui bien en direct : connexions TCP établies par programme, vues par `psutil` sans droits
particuliers (toutes les 5 s tant que la page est affichée).

### Le direct (droits administrateur, sur demande)

La vue « En direct » lit la **trace noyau du réseau de Windows** (ETW, fournisseur `Microsoft-Windows-Kernel-Network`, celui du
Gestionnaire des tâches) : chaque envoi ou réception TCP/UDP, IPv4 ou IPv6, avec le numéro du processus et le nombre d'octets.
Windows réserve l'activation de ce fournisseur aux administrateurs (vérifié le 2026-12-26 : une session se crée avec le
groupe « Utilisateurs du journal de performances », mais `EnableTraceEx2` répond « accès refusé »).

- **Assistant élevé** : un second processus (`SardiPing.exe --live-helper NOM`) démarré par la fenêtre de consentement de
  Windows (`ShellExecute` « runas »), jamais au démarrage ni sans clic. Il crée une session temps réel `SardiPing-Network`
  (sans fichier), compte les octets par processus et envoie **une ligne JSON par seconde** à l'application par un canal local
  (socket réservé à l'utilisateur, nom aléatoire). Il ne lit rien de ce canal : aucun ordre ne peut lui venir de
  l'application ; il s'arrête tout seul quand le canal se ferme (≤ 1 s) et arrête sa session (une session laissée par un
  assistant tué est arrêtée au démarrage suivant).
- **Vérifié sur la machine d'essai** : un téléchargement de 30 000 000 octets apparaît à 30 046 859 octets reçus
  (en-têtes TLS et TCP compris) pour le programme qui l'a fait ; 30 Mo échangés en boucle locale n'apparaissent pas.
- **Limites** : le trafic de bouclage (127.x.x.x, ::1) est exclu, celui du réseau local compte (comme dans le Gestionnaire des
  tâches) ; les octets sont ceux vus par TCP/UDP (sans les en-têtes Ethernet ni IP), donc un peu inférieurs à ce que voit la
  carte ; les programmes sont regroupés par nom de fichier (tous les processus `chrome.exe` ensemble, tous les services
  hébergés par `svchost.exe` ensemble) ; un processus déjà terminé s'affiche « PID n » ; la moyenne porte sur 3 secondes.
- L'exécutable lancé en administrateur est celui de SardiPing, placé dans un dossier que l'utilisateur peut modifier
  (installation par utilisateur, non signée) : Windows affiche donc « éditeur inconnu » dans la fenêtre de consentement.
- **Liste qui ne bouge pas** : un programme entre dans la liste dès que sa moyenne sur 3 secondes atteint 1 Ko/s, puis y
  reste tant que le direct est actif (à 0 % s'il se tait) ; les programmes plus calmes comptent quand même dans les parts.

### L'enregistrement (deux modes, sur la durée)

**« Détaillé par programme »** réutilise l'assistant du direct : chaque seconde, les octets de chaque programme sont
**ajoutés** à des totaux (rien d'autre n'est gardé), plus le pic de débit. **« Total seulement »** n'utilise ni l'assistant
ni le consentement : le volume est lu dans le compteur de Windows (voir « Le total de la connexion ») entre le début et la fin,
75 s après la fin ; il continue si SardiPing est fermé (le début, la durée et le mode sont gardés dans le réglage
`running_recording` et l'enregistrement se termine à l'ouverture suivante, à l'heure prévue). À la fin :

- **Volume** = en mode détaillé, somme des octets vus par la trace, par programme et au total, avec les mêmes limites que le
  direct (bouclage exclu, réseau local compris, octets TCP/UDP sans en-têtes Ethernet ni IP) ; en mode total, le compteur de
  Windows (réseau local compris, tunnels exclus). Le **débit moyen** est ce volume divisé par la durée **réellement
  couverte** (en mode détaillé, les secondes sans échantillon ne comptent pas) ; le **pic** (mode détaillé seulement) est le
  plus haut débit d'une seconde. Si Windows ne répond pas à la lecture finale, le résumé le dit : aucun zéro inventé.
- **Ping** : moyenne, maximum, pertes, disponibilité et coupures viennent de l'historique de la surveillance sur la période
  (agrégats par minute entière), pas d'une mesure propre à l'enregistrement.
- **Part de la ligne** : « le descendant moyen représente X % de votre dernier test de débit » compare à la dernière mesure
  du test de débit (datée), pas à la capacité réelle de la ligne ; sans test, la ligne est absente.
- **État de fin** : terminé, arrêté par l'utilisateur, ou interrompu (l'assistant s'est arrêté : droits retirés, SardiPing
  fermé). Un enregistrement interrompu garde ce qui a été compté.
- **Stockage** : seul le dernier enregistrement terminé est gardé (réglage `last_recording`, quelques centaines d'octets).
  Un enregistrement détaillé en cours vit en mémoire et **est perdu si SardiPing se ferme avant la fin** ; un enregistrement
  « total seulement » est repris (`running_recording`). Limite : fermer SardiPing pendant les 75 s d'attente qui suivent un
  « Arrêter maintenant » perd l'heure d'arrêt, et l'enregistrement se termine à son heure prévue.

## Unités

Mb/s = mégabits par seconde (1 Mb/s = 125 000 octets/s), l'unité des offres des fournisseurs ; Mo/s = mégaoctets par
seconde (10⁶ octets). Le choix de l'unité principale est dans Paramètres → Affichage et vaut pour tous les débits affichés ; l'autre unité
reste toujours donnée (entre parenthèses ou en légende). Les débits en Mo/s passent en Ko/s sous 1 Mo/s.
