# Essais à faire à la main

Ce que les tests automatiques ne peuvent pas couvrir (écran réel, réseau réel, matériel). État au 2026-12-26 : **aucun
de ces essais n'a encore été fait sur un écran réel** ; seuls une exécution hors écran, `--self-test` et un essai de bout
en bout par `--api` sur le vrai réseau ont été faits. Cochez au fur et à mesure.

## Lancement et fenêtres

- [ ] `python -m sardiping` : la fenêtre compacte s'ouvre (≈ 380 × 390), six modules, état « stable » en quelques secondes.
- [ ] Barre de titre ReefKit : pas de cadre Windows, logo et nom, ancre / épingle / options / réduire / fermer ; l'ancre ouvre la fenêtre complète sur le tableau de bord ; glisser la barre
  déplace la fenêtre (y compris l'aimantation aux bords) ; double-clic ouvre la fenêtre complète ; réduire puis cliquer le
  bouton de la barre des tâches la restaure ; coins arrondis nets sur un fond clair et sur un fond sombre.
- [ ] Fenêtre complète sans cadre : coin en bas à droite redimensionne, double-clic sur la barre agrandit / restaure,
  réduire et fermer (qui la masque) fonctionnent, Alt+Tab et la barre des tâches la montrent.
- [ ] Logo : icône de la barre des tâches, d'Alt+Tab, de la zone de notification (16 px lisible ?), de l'installeur et de
  `SardiPing.exe` dans l'Explorateur.
- [ ] Déplier / replier l'évolution : la fenêtre grandit et revient, sans clignoter, sans dépasser l'écran ; essayer sur un
  écran bas (1366 × 768) et avec une mise à l'échelle 125 %, 150 %, 200 %.
- [ ] Toujours au premier plan : la fenêtre reste au-dessus d'une autre ; décocher la rend normale. Même essai avec l'épingle de la
  fenêtre complète (réglage indépendant, pas dans Paramètres) ; elle est conservée au redémarrage et un enregistrement des Paramètres ne la change pas.
- [ ] Glisser-déposer entre emplacements ; « rétablir la disposition par défaut ».
- [ ] ⋯ (ou clic droit) sur un module : la fenêtre de choix s'ouvre (centrée sur la fenêtre, au-dessus même en « toujours au
  premier plan »), les vingt-trois aperçus en quatre catégories (la dernière, « Redémarrage », sous Statistiques) avec les valeurs du moment, le module actuel encadré ; un clic le
  remplace ; « Vider l'emplacement » donne un grand « + » ; clic sur le « + » : même fenêtre ; Échap ou Annuler : rien ne change ;
  défilement à la molette ; la fenêtre tient sur l'écran (petit écran compris).
- [ ] Module « État » : « Stable » en vert (rien de coupé), l'infobulle donne « Connexion stable » ; débrancher le câble :
  « Déconnectée » / « Coupée » en rouge, lisible en entier. « Dernier descendant / montant » : titre entier.
- [ ] Fermer / relancer : position et disposition retrouvées ; deuxième lancement : la fenêtre existante passe devant
  (instance unique).
- [ ] Fenêtre complète : les sept pages, `Ctrl+1…7`, redimensionnement (minimum 860 × 610), thème lisible.
- [ ] Page « Modules » (sous Tests de débit) : les vingt-trois modules par catégorie avec les valeurs du moment, mises à jour chaque seconde ;
  ceux de la fenêtre compacte sont encadrés (changer la disposition de la compacte change les cadres) ; un clic sur une action la lance
  (annulable d'un second clic) ; un clic sur un module de surveillance ne fait rien ; survol = explication.
- [ ] Page Applications : la première lecture prend une trentaine de secondes (« Lecture des données de Windows… »),
  puis les trois périodes répondent en quelques secondes ; les grandes applications (navigateur, jeux) sont en tête ;
  le nombre de connexions se met à jour tout seul ; les bulles « ? » s'ouvrent ; sans le compteur (service Windows
  arrêté), un message l'explique au lieu d'une liste vide.
- [ ] Applications → « En direct » → « Activer le direct » : la fenêtre de consentement Windows apparaît (programme
  `SardiPing.exe`, éditeur inconnu) ; **Non** : message « refusée », bouton « Réessayer », rien ne reste actif ;
  aucune autre fenêtre (blanche ou « ne répond pas ») pendant que la demande est ouverte, même au bout d'une minute ; **Oui** : après quelques secondes la liste se remplit, le navigateur passe en tête pendant un téléchargement, le total
  s'affiche en haut à droite. Quitter SardiPing : plus aucun `SardiPing.exe` (Gestionnaire des tâches, détails, colonne
  « Élevé »). Quitter la vue ou la page : l'assistant s'arrête au bout d'une minute.
- [ ] Applications → « En direct » : un programme qui a affiché du trafic reste dans la liste (à 0 %) quand il se tait ; avec
  plus de lignes que la fenêtre, la position de défilement ne saute pas toutes les secondes.
- [ ] Applications, en haut « Consommation totale » : 24 heures, 7 jours et 30 jours (↓ et ↑) apparaissent en une dizaine de secondes
  à la première ouverture ; comparer avec Windows (Paramètres → Réseau et Internet → Utilisation des données → par réseau, mêmes
  durées) : écart de l'ordre de 1 % ; relancer un téléchargement de ~1 Go et vérifier que le total monte dans la minute ou deux.
- [ ] Applications → « Enregistrement » → mode « Total seulement » (par défaut) : choisir 5 min → « Démarrer » : **aucune fenêtre
  Windows** ; « Utilisé jusqu'ici » se met à jour pendant l'enregistrement (page affichée) ; à la fin, « Lecture du compteur de
  Windows… » une minute environ, puis le résumé (données utilisées cohérentes avec un téléchargement connu, ping moyen) et la
  notification. Refaire en **fermant SardiPing** (icône de la zone de notification → Quitter) au milieu, en le rouvrant après
  l'heure prévue : le résumé est là, couvrant toute la durée prévue. Sous 5 minutes, le total est approximatif (annoncé à l'écran).
- [ ] Applications → « Enregistrement » → mode « Détaillé par programme » : choisir 2 min → « Démarrer » (fenêtre de consentement Windows, une seule fois) ;
  la barre avance, « il reste » baisse, le tableau se remplit ; ouvrir une autre page et revenir : l'enregistrement continue ;
  à la fin, notification « Enregistrement terminé » et résumé (données utilisées, débit moyen et pic, ping moyen) ; fermer
  la fenêtre complète / la rouvrir : le dernier résumé est toujours là ; « Nouvel enregistrement » le remplace.
  « Arrêter maintenant » donne le résumé « arrêté ». Refuser Windows : message, rien ne tourne. Un enregistrement long
  (1 h ou plus) : SardiPing ouvert (même réduit en zone de notification), le résultat est cohérent avec le Gestionnaire des tâches.
- [ ] Applications → 24 heures (première lecture) : une barre de chargement s'anime pendant la lecture, puis disparaît.
- [ ] Page Applications : la colonne « % » (13 %, 4,6 %, « < 1 % », infobulle « Pourcentage d'utilisation ») suit la barre ; les parts de la liste font 100 %.
- [ ] Paramètres → Affichage → « Mo/s » : modules, tuiles du dernier résultat, progression d'un test, graphiques,
  Historique et page Applications passent en Mo/s (l'autre unité en légende) ; revenir à Mb/s.
- [ ] Clavier seul : Tab, Entrée / Espace sur un module, Ctrl+flèches.

## Zone de notification et démarrage

- [ ] Icône visible, menu (ouvrir compacte / complète, pause, quitter), double-clic.
- [ ] Fermer la compacte garde la surveillance ; « Quitter » l'arrête vraiment (aucun `SardiPing.exe` restant).
- [ ] `--background` : aucune fenêtre, icône seule.
- [ ] Démarrer avec Windows : coché → valeur `HKCU\…\Run\SardiPing` ; décoché → retirée ; ouverture de session suivante.
- [ ] Notifications de coupure / retour / dégradation / fin d'enregistrement : visibles, ne volent pas le focus, avec le logo de la
  mascotte en en-tête (à côté de « SardiPing ») **et** dans le corps (pas la pastille bleue « i » de Windows).

## Réseau réel

- [ ] Débrancher le câble ou couper le Wi-Fi 30 s : état « interface coupée » ou « coupure », pas de boîte d'erreur ;
  retour : « reconnecté » puis « stable » ; la panne est dans l'Historique avec une durée plausible.
- [ ] Mise en veille 2 min puis réveil : **aucune** coupure enregistrée pour cette période.
- [ ] Pause de la surveillance (zone de notification) : aucune coupure comptée.
- [ ] Débit utilisé : lancer un gros téléchargement (autre programme) : « descendant » monte, ordre de grandeur cohérent
  avec le Gestionnaire des tâches ; au repos il retombe.
- [ ] Pare-feu qui filtre l'ICMP : la latence passe en TCP et l'interface le signale.
- [ ] Diagnostic avec et sans Internet : verdict « probable », jamais « panne de votre fournisseur ».
- [ ] Diagnostic → « Réparer la connexion » : la carte active est présélectionnée ; « Redémarrer » ouvre la demande d'autorisation de
  Windows (la refuser : message « refusé », la connexion ne bouge pas) ; l'accepter : coupure de quelques secondes puis retour,
  la liste se rafraîchit ; le message dit si la carte a retrouvé une liaison (30 s au plus ; avec plusieurs cartes, on attend celles qui
  étaient connectées). Désactiver une carte à la main puis « Redémarrer » la
  rallume. Carte absente (Wi-Fi retiré) : pas de plantage. Avec Ethernet **et** Wi-Fi connectés au même routeur, redémarrer l'un
  ne coupe pas Internet (l'autre prend le relais) : c'est normal, la preuve est dans le journal Windows (NetworkProfile).
- [ ] Modules « Redémarrer Ethernet », « Redémarrer Wi-Fi » et « Tout redémarrer » (page Modules et fenêtre compacte) : un clic
  = une demande d'autorisation Windows ; la carte dit « En cours » puis « fait · à l'instant » ; une notification résume ; un
  second clic pendant l'attente ne fait rien ; « Tout redémarrer » rallume aussi une carte désactivée ; « Redémarrer Ethernet »
  sur un PC sans Ethernet : « aucune carte » et aucune demande d'autorisation. Ignorer la demande d'autorisation plus de 2 minutes :
  « délai dépassé ». Cliquer sur un autre module « Redémarrer » pendant une réparation : « déjà en cours ».

## Tests de débit (à faire **avant toute publication**)

- [ ] Sans serveur ajouté : « Test complet » mesure tout de suite avec Cloudflare (page Tests de débit : « Serveur :
  Cloudflare », note sur l'adresse IP) ; comparer avec un autre outil ; couper le réseau en cours de test : échec
  clair, aucun chiffre inventé.
- [ ] Avec un **vrai serveur LibreSpeed** (le vôtre ou un serveur public dont les conditions l'autorisent) : ajouter,
  lancer « complet » ; comparer avec un autre outil ; **vérifier que le protocole (`empty.php`, `garbage.php?ckSize=`)
  est bien accepté** — jamais vérifié hors serveur local de test ; vérifier qu'il passe avant Cloudflare et que le
  sélecteur permet de revenir à Cloudflare.
- [ ] Page Tests de débit : après un test, les tuiles (descendant, montant, pic, latence, gigue) sont lisibles ; chaque « ? »
  ouvre la bulle de la mascotte à côté du bouton (fenêtre au bord de l'écran, deuxième écran, DPI 125–200 %), se ferme
  d'un clic ailleurs ou par `Échap`, et reste accessible au clavier (`Tab`, `Entrée`).
- [ ] Survol de chaque module (fenêtre compacte, tableau de bord, fenêtre de choix) : l'infobulle donne le nom et une ou deux lignes claires pour
  un non-expert ; elle ne sort pas de l'écran au bord droit ; survoler le titre, la valeur ou le bas de la carte donne la même infobulle ;
  les titres « Latence/Ping », « Latence/Ping moy. » et « Latence/Ping max. » ne sont pas coupés.
- [ ] Clic sur la mascotte (fenêtre complète) : le poisson sort du compteur, apparaît à quatre endroits avec des ondes de chaque côté, revient ;
  le logo se reforme à l'identique ; fluide (pas de saccade), les boutons restent cliquables pendant l'animation, redimensionner ou fermer
  la fenêtre l'arrête et rend le logo intact ; DPI 125–200 %, fenêtre maximisée, deuxième écran.
- [ ] Annuler en cours de téléchargement et d'envoi : retour immédiat, fenêtre fluide, aucun processus ni fil restant.
- [ ] Téléchargement réel de 50 Mo : le volume est annoncé avant ; le plafond par test et par jour bloque bien ; aucun
  fichier n'est créé (dossier `%TEMP%` inchangé).
- [ ] Pendant un test, la surveillance continue et ne déclare ni coupure ni ralentissement dû au test.

## Assistants

- [ ] `SardiPing.exe --api` avec une demande `network.status` (instance lancée) puis SardiPing fermé : `not_running` ;
  avec `start_app: true` : démarrage en arrière-plan.
- [ ] Décocher « Autoriser les assistants » : tout est refusé sauf `app.info`.
- [ ] `speedtest.run` d'un assistant : refusé si « tests actifs » est décoché ; annulation d'un test lancé par l'utilisateur
  refusée.

## Livrables

- [ ] `scripts\build_windows.ps1` : zip, installeur, `SHA256SUMS.txt`, `--self-test`, démarrage depuis l'archive.
- [ ] Installeur : installation par utilisateur seulement (aucune demande d'élévation, même lancé en administrateur), raccourci, lancement, mise à jour par-dessus, désinstallation (données
  conservées par défaut ; case « supprimer » ; valeur `Run` retirée).
- [ ] SmartScreen : l'exécutable n'est pas signé ; un avertissement « éditeur inconnu » est normal.
