"""The catalogue of compact-window modules: identifiers, categories and titles (no behaviour, no Qt).

``ui/modules/catalog.py`` attaches to each identifier the function that reads a ``Snapshot``; a test keeps both lists
identical. The layout stored in the settings is a list of exactly ``SLOTS`` identifiers, ``""`` being an empty slot.
"""

from __future__ import annotations

from dataclasses import dataclass

SLOTS = 6
EMPTY = ""


@dataclass(frozen=True)
class ModuleInfo:
    id: str
    category: str  # monitoring | action | statistics | restart
    title: str  # at most ~120 px of the card's small font: "Latence/Ping moyenne" is already too long
    about: str  # what it means for someone who is no expert: the tooltip, in one or two lines


MODULES: tuple[ModuleInfo, ...] = (
    ModuleInfo(
        "status",
        "monitoring",
        "État de la connexion",
        "Dit en un mot si votre connexion Internet marche bien : stable, ralentie ou coupée.",
    ),
    ModuleInfo(
        "latency",
        "monitoring",
        "Latence/Ping",
        "Temps d'aller-retour d'un message vers Internet. Plus c'est bas, plus tout réagit vite.",
    ),
    ModuleInfo(
        "latency_avg",
        "monitoring",
        "Latence/Ping moy.",
        "Temps de réponse (ping) moyen sur environ une minute : plus fiable qu'une seule mesure.",
    ),
    ModuleInfo(
        "latency_max",
        "monitoring",
        "Latence/Ping max.",
        "Pire temps de réponse de la dernière minute : repère les à-coups que la moyenne cache.",
    ),
    ModuleInfo(
        "jitter",
        "monitoring",
        "Gigue (jitter)",
        "Variation du temps de réponse. Une gigue élevée rend les appels vidéo et les jeux saccadés.",
    ),
    ModuleInfo(
        "loss",
        "monitoring",
        "Pertes de paquets",
        "Part des messages de test sans réponse. Quelques % suffisent à couper appels et jeux.",
    ),
    ModuleInfo(
        "down_rate",
        "monitoring",
        "Débit descendant",
        "Ce que votre ordinateur reçoit en ce moment (vidéos, sites), pas la vitesse maximale.",
    ),
    ModuleInfo(
        "up_rate",
        "monitoring",
        "Débit montant",
        "Ce que votre ordinateur envoie en ce moment (fichiers, visio), pas la vitesse maximale.",
    ),
    ModuleInfo(
        "dns",
        "monitoring",
        "État du DNS",
        "Le DNS traduit le nom d'un site en adresse. En panne, plus aucun site ne s'ouvre.",
    ),
    ModuleInfo(
        "wifi",
        "monitoring",
        "Signal Wi-Fi",
        "Qualité du signal Wi-Fi. Trop faible, il ralentit la connexion : rapprochez-vous de la box.",
    ),
    ModuleInfo(
        "act_speedtest",
        "action",
        "Speedtest complet",
        "Mesure la vitesse de réception, la vitesse d'envoi et le ping. Consomme un peu de données.",
    ),
    ModuleInfo(
        "act_down",
        "action",
        "Test descendant",
        "Mesure seulement la vitesse de réception (téléchargement). Consomme un peu de données.",
    ),
    ModuleInfo(
        "act_up",
        "action",
        "Test montant",
        "Mesure seulement la vitesse d'envoi (téléversement). Consomme un peu de données.",
    ),
    ModuleInfo(
        "act_real_download",
        "action",
        "Téléchargement réel",
        "Télécharge un fichier de test (sans l'enregistrer) pour voir la vitesse réellement obtenue.",
    ),
    ModuleInfo(
        "act_diagnose",
        "action",
        "Diagnostic réseau",
        "Cherche pourquoi Internet ne va pas (réseau, box, DNS, sites) et donne la cause probable.",
    ),
    ModuleInfo(
        "last_down",
        "statistics",
        "Dernier descendant",
        "Vitesse de réception mesurée lors du dernier test, avec l'heure à laquelle il a été fait.",
    ),
    ModuleInfo(
        "last_up",
        "statistics",
        "Dernier montant",
        "Vitesse d'envoi mesurée lors du dernier test, avec l'heure à laquelle il a été fait.",
    ),
    ModuleInfo(
        "availability",
        "statistics",
        "Disponibilité",
        "Part de la journée où Internet a fonctionné. 99,9 % correspond à environ 1 minute de coupure.",
    ),
    ModuleInfo(
        "outages_today",
        "statistics",
        "Coupures aujourd'hui",
        "Nombre de fois où la connexion s'est coupée aujourd'hui, et durée totale de ces coupures.",
    ),
    ModuleInfo(
        "last_outage",
        "statistics",
        "Dernière coupure",
        "Quand a eu lieu la dernière coupure, et combien de temps elle a duré.",
    ),
    ModuleInfo(
        "act_restart_wired",
        "restart",
        "Redémarrer Ethernet",
        "Redémarre la carte Ethernet, ou la rallume si elle est désactivée. Windows demande votre accord ; coupure de quelques secondes.",
    ),
    ModuleInfo(
        "act_restart_wifi",
        "restart",
        "Redémarrer Wi-Fi",
        "Redémarre la carte Wi-Fi, ou la rallume si elle est désactivée. Windows demande votre accord ; coupure de quelques secondes.",
    ),
    ModuleInfo(
        "act_restart_all",
        "restart",
        "Tout redémarrer",
        "Redémarre toutes les cartes réseau (Ethernet et Wi-Fi) et rallume celles qui sont désactivées. Coupure de quelques secondes.",
    ),
)
MODULE_IDS = tuple(m.id for m in MODULES)
CATEGORIES = (
    ("monitoring", "Surveillance"),
    ("action", "Actions"),
    ("statistics", "Statistiques"),
    ("restart", "Redémarrage"),  # apart from the tests: a restart cuts the connection
)

# Five modules, the sixth slot left empty (its big "+" invites the user to add one): the state now, the two numbers that say whether
# the line is good (latency, loss), what happened today (outages), and the full speed test.
DEFAULT_LAYOUT = ["status", "latency", "loss", "outages_today", "act_speedtest", EMPTY]


def clean_layout(raw: object) -> list[str]:
    """A valid layout from whatever was stored: unknown identifiers become empty slots, the length is fixed."""
    items = (
        [x if isinstance(x, str) and (x in MODULE_IDS or x == EMPTY) else EMPTY for x in raw]
        if isinstance(raw, list)
        else []
    )
    items = items[:SLOTS]
    return items + [EMPTY] * (SLOTS - len(items)) if items else list(DEFAULT_LAYOUT)


def assign(layout: list[str], slot: int, module_id: str) -> list[str]:
    """Put ``module_id`` in ``slot``. A module already shown elsewhere moves: the two slots swap (never twice the same)."""
    items = clean_layout(layout)
    if module_id != EMPTY and module_id not in MODULE_IDS:
        raise ValueError(f"unknown module: {module_id}")
    if module_id != EMPTY and module_id in items:
        items[items.index(module_id)] = items[slot]
    items[slot] = module_id
    return items


def swap(layout: list[str], a: int, b: int) -> list[str]:
    items = clean_layout(layout)
    items[a], items[b] = items[b], items[a]
    return items
