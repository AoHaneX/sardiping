# Spécification de SardiPing 1.0

## Objet

Surveiller en continu la connexion Internet d'un PC Windows, localement, et faire apparaître clairement ce qui se
passe : latence, gigue, pertes, débit utilisé, coupures, ralentissements ; lancer à la demande des tests de débit et
un diagnostic ; mémoriser l'historique ; se laisser interroger par un assistant.

Hors périmètre de la 1.0 : surveillance de plusieurs interfaces à la fois, IPv6 (ICMP), traceroute, supervision
d'autres machines, alertes par courriel, serveur de test de débit hébergé par ReefKit, mascotte officielle, traduction anglaise
(l'architecture est prête : `i18n.tr`).

## Fenêtre compacte (au démarrage)

- ≈ 380 × 390, **sans cadre Windows** : la barre de titre commune de ReefKit (logo, nom, ancre = tableau de bord de la fenêtre complète, épingle, options, réduire, fermer ;
  glisser pour déplacer, double-clic pour ouvrir la fenêtre complète), l'état, l'interface, **six emplacements** (2 × 3),
  évolution en temps réel repliable (repliée par défaut ; la fenêtre grandit sans recréer les services, jamais au-delà de
  l'écran). La fenêtre complète s'ouvre aussi par le menu des options et par la zone de notification.
- Options : toujours au premier plan, afficher/masquer l'interface et l'évolution, mémoriser la position, rétablir la
  disposition par défaut, réduire dans la zone de notification.
- Disposition par défaut (décision du 2026-12-27) : état de la connexion, latence/ping, pertes, coupures aujourd'hui, speedtest complet ;
  le sixième emplacement reste vide (grand « + »). Les dispositions déjà enregistrées ne changent pas ; « rétablir la disposition par défaut »
  applique la nouvelle.
- Modules (23, en quatre catégories) : *surveillance* (état, latence actuelle / moyenne / maximale, gigue, pertes, débit descendant / montant
  utilisés, DNS, Wi-Fi), *actions* (speedtest complet, test descendant, test montant, téléchargement réel, diagnostic),
  *statistiques* (dernier descendant / montant mesuré, disponibilité, coupures aujourd'hui, dernière coupure),
  *redémarrage* (Redémarrer Ethernet, Redémarrer Wi-Fi, Tout redémarrer : une demande d'autorisation, une seule réparation à la fois).
- Un module d'action se lance au clic ; ⋯ (ou clic droit, touche Menu) ouvre la fenêtre de choix (aperçus des vingt-trois modules par
  catégorie, valeurs de maintenant) qui le remplace ; glisser-déposer pour réordonner ;
  un emplacement peut être vide (un grand « + » qui ouvre la même fenêtre) ; un module n'apparaît qu'une fois (le placer ailleurs échange les deux emplacements) ;
  la disposition est enregistrée automatiquement ; un seul service réseau partagé.

## Fenêtre complète

≈ 1100 × 750, sans cadre Windows non plus (même barre de titre : réduire, fermer, double-clic pour agrandir, coin pour
redimensionner), `Ctrl+1…7` : **Dashboard** (état, courbes, indicateurs), **Tests de débit** (serveurs, lancement,
progression, résultats, téléchargement réel), **Modules** (les vingt-trois modules de la fenêtre compacte d'un coup, valeurs du moment), **Diagnostic** (vérifications et cause probable), **Historique** (pannes,
ralentissements, retours, tests ; statistiques par période ; export CSV / JSON), **Applications** (ce que chaque
programme a reçu et envoyé sur 24 heures, 7 ou 30 jours ; **en direct**, à la seconde, avec le consentement
de Windows à chaque activation ; **enregistrement** sur une durée choisie, avec le résumé des données utilisées, du débit moyen et du ping (mode « total
seulement » lu dans le compteur de Windows, sans droits et repris à la réouverture, ou mode détaillé par programme avec parts et
pic) ; en haut, le **total de la connexion** sur 24 heures, 7 et 30 jours ; ses connexions ouvertes), **Paramètres** (tout est réglable).
La fermer la masque ; la surveillance continue.

## Moteur

Indépendant des fenêtres ; trois fils (latence, débit, vérification approfondie) qui ne s'empilent jamais ; états
stable, dégradé, latence élevée, pertes de paquets, DNS défaillant, coupure, interface coupée, reconnecté, inconnu et
pause, détaillés dans `docs/mesures-reseau.md`.

## Données

SQLite dans `%LOCALAPPDATA%\BlueShrimp\SardiPing` (WAL) : un enregistrement par minute (30 jours), regroupé par heure
au-delà, événements, pannes et tests (365 jours) ; migrations de schéma versionnées ; base d'une version plus récente
refusée avec un message clair ; base illisible mise de côté (jamais écrasée) ; reprise après arrêt brutal. Aucune sonde
individuelle n'est stockée.

## Système

Instance unique ; `--background` ; zone de notification (fermeture ou réduction qui gardent la surveillance, réglable) ;
démarrage avec Windows **désactivé par défaut**, par la clé `Run` de l'utilisateur, sans droits administrateur ;
notifications (coupure, retour, dégradation) réglables et sans voler le focus.

## Assistants

Voir `docs/reefkit-tools.md`.

## Qualité

Pytest (Qt hors écran, sondes simulées, serveur de débit local), Ruff, mypy, bandit, pip-audit ; `--self-test` du
programme livré ; tests Windows réels à part (`windows_real`) ; essais à la main listés dans `docs/tests-manuels.md`.
