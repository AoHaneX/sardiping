"""What each compact-window module shows. Pure functions of a ``Snapshot``: no Qt, so they are tested without a screen.

``render(module_id, snapshot, settings)`` returns a ``View``: a main value, a one-line caption and a tone
(``ok`` | ``warn`` | ``bad`` | ``""``). Rates say what they are: **used** (what this PC transfers) or **measured** (what a
speed test found). A value that cannot be known is ``—``, never a made-up zero.
"""

from __future__ import annotations

from dataclasses import dataclass

from ...core.units import format_duration, format_ms, format_pct, format_rate
from ...i18n import tr
from ...models.modules import MODULE_IDS
from ...models.records import ConnState
from ...models.settings import Settings
from ...models.snapshot import Snapshot

ACTIONS = {
    "act_speedtest": "full",
    "act_down": "down",
    "act_up": "up",
    "act_real_download": "download",
    "act_diagnose": "diagnostic",
    "act_restart_wired": "restart_wired",
    "act_restart_wifi": "restart_wifi",
    "act_restart_all": "restart_all",
}
REPAIRS = {
    "restart_wired": "wired",
    "restart_wifi": "wifi",
    "restart_all": "all",
}  # the actions that restart cards, not tests
REPAIR_RESULT = {  # outcome of ``services.adapters.repair``: the short caption of the card, the sentence of the notification
    "ok": ("fait", "La connexion a été redémarrée."),
    "down": ("sans liaison", "Redémarrée, mais aucune carte n'a retrouvé de liaison : vérifiez le câble ou le Wi-Fi."),
    "denied": ("refusé", "Accord Windows refusé : rien n'a été modifié."),
    "failed": ("échec", "Windows n'a pas pu redémarrer la carte réseau."),
    "none": ("aucune carte", "Aucune carte réseau de ce type n'a été trouvée."),
    "timeout": (
        "délai dépassé",
        "Windows n'a pas répondu à temps : vérifiez la demande d'autorisation et l'état de la carte.",
    ),
    "busy": ("déjà en cours", "Une autre réparation est déjà en cours."),
}
CHART_OF = {  # a click on these monitoring modules opens the live chart on the matching curve
    "latency": "latency",
    "latency_avg": "latency",
    "latency_max": "latency",
    "jitter": "latency",
    "loss": "loss",
    "down_rate": "down",
    "up_rate": "up",
}
PAGE_OF = {  # the full-window page that explains a module that has no curve
    "status": "diagnostic", "dns": "diagnostic", "wifi": "diagnostic", "last_down": "speed", "last_up": "speed",
    "availability": "history", "outages_today": "history", "last_outage": "history",
}  # fmt: skip
STATE_TEXT = {
    ConnState.STABLE: ("Connexion stable", "ok"),
    ConnState.DEGRADED: ("Connexion dégradée", "warn"),
    ConnState.HIGH_LATENCY: ("Latence élevée", "warn"),
    ConnState.PACKET_LOSS: ("Pertes de paquets", "warn"),
    ConnState.DNS_FAILURE: ("DNS probablement en panne", "bad"),
    ConnState.OFFLINE: ("Internet probablement coupé", "bad"),
    ConnState.INTERFACE_DOWN: ("Interface déconnectée", "bad"),
    ConnState.RECONNECTED: ("Connexion rétablie", "ok"),
    ConnState.UNKNOWN: ("État inconnu", ""),
    ConnState.PAUSED: ("Surveillance en pause", ""),
}


STATE_SHORT = {  # the state module is a small card: one word that fits (the full sentence is its tooltip)
    ConnState.STABLE: "Stable",
    ConnState.DEGRADED: "Dégradée",
    ConnState.HIGH_LATENCY: "Latence",
    ConnState.PACKET_LOSS: "Pertes",
    ConnState.DNS_FAILURE: "Panne DNS",
    ConnState.OFFLINE: "Coupée",
    ConnState.INTERFACE_DOWN: "Déconnectée",
    ConnState.RECONNECTED: "Rétablie",
    ConnState.UNKNOWN: "Inconnu",
    ConnState.PAUSED: "En pause",
}


@dataclass(frozen=True)
class View:
    value: str
    caption: str = ""
    tone: str = ""
    detail: str = ""  # the whole sentence when the value is a short form of it: shown as the tooltip


def state_text(snap: Snapshot) -> tuple[str, str]:
    text, tone = STATE_TEXT[snap.state]
    return tr(text), tone


def ago(ts: float | None, now: float) -> str:
    if ts is None:
        return "—"
    seconds = max(0.0, now - ts)
    if seconds < 90:
        return tr("à l'instant")
    return tr("il y a {d}").format(d=format_duration(seconds // 60 * 60 if seconds < 3600 else seconds // 600 * 600))


def _unit_rate(bps: float | None, settings: Settings) -> str:
    return format_rate(bps, settings.rate_unit)


def _latency_tone(ms: float | None, settings: Settings) -> str:
    if ms is None:
        return ""
    return "bad" if ms > 2 * settings.latency_warn_ms else "warn" if ms > settings.latency_warn_ms else "ok"


def _method(snap: Snapshot) -> str:
    return {"icmp": tr("ping ICMP"), "tcp": tr("connexion TCP (pas un ping)"), "none": tr("aucune mesure")}[snap.method]


def _last_speed(snap: Snapshot, bps: float | None, settings: Settings) -> View:
    if bps is None:
        return View("—", tr("aucun test mesuré"))
    return View(_unit_rate(bps, settings), tr("mesuré {when}").format(when=ago(snap.last_test_ts, snap.ts)))


def render(module_id: str, snap: Snapshot, settings: Settings) -> View:
    if module_id not in MODULE_IDS:
        raise KeyError(module_id)
    if module_id == "status":
        text, tone = state_text(snap)
        return View(tr(STATE_SHORT[snap.state]), snap.interface or tr("aucune interface"), tone, detail=text)
    if module_id == "latency":
        return View(format_ms(snap.latency_ms), _method(snap), _latency_tone(snap.latency_ms, settings))
    if module_id == "latency_avg":
        return View(
            format_ms(snap.latency_avg_ms),
            tr("sur {n} sondes").format(n=snap.probes),
            _latency_tone(snap.latency_avg_ms, settings),
        )
    if module_id == "latency_max":
        return View(format_ms(snap.latency_max_ms), tr("sur {n} sondes").format(n=snap.probes))
    if module_id == "jitter":
        caption = tr("variation de latence") if snap.jitter_ms is not None else tr("pas assez de mesures")
        tone = "" if snap.jitter_ms is None else "warn" if snap.jitter_ms > settings.jitter_warn_ms else "ok"
        return View(format_ms(snap.jitter_ms), caption, tone)
    if module_id == "loss":
        loss = snap.loss_pct
        tone = (
            ""
            if loss is None
            else "bad"
            if loss >= 2 * settings.loss_warn_pct
            else "warn"
            if loss >= settings.loss_warn_pct
            else "ok"
        )
        return View(format_pct(loss, 0 if loss in (None, 0) else 1), tr("sur {n} sondes").format(n=snap.probes), tone)
    if module_id == "down_rate":
        return View(_unit_rate(snap.rx_bps, settings), tr("descendant · utilisé"))
    if module_id == "up_rate":
        return View(_unit_rate(snap.tx_bps, settings), tr("montant · utilisé"))
    if module_id == "dns":
        if snap.dns_ok is None:
            return View("—", tr("pas encore vérifié"))
        return View(
            tr("OK") if snap.dns_ok else tr("Échec"),
            format_ms(snap.dns_ms) if snap.dns_ok else tr("résolution de noms"),
            "ok" if snap.dns_ok else "bad",
        )
    if module_id == "wifi":
        if snap.wifi_signal is None:
            return View("—", tr("pas de Wi-Fi"))
        return View(
            f"{snap.wifi_signal} %",
            tr("signal Wi-Fi"),
            "bad" if snap.wifi_signal < 30 else "warn" if snap.wifi_signal < 55 else "ok",
        )
    if module_id in ACTIONS:
        return View(tr("Lancer"), "")  # the card adds the last result or the progress itself
    if module_id == "last_down":
        return _last_speed(snap, snap.last_down_bps, settings)
    if module_id == "last_up":
        return _last_speed(snap, snap.last_up_bps, settings)
    if module_id == "availability":
        a = snap.availability_pct
        return View(
            format_pct(a, 2),
            tr("aujourd'hui"),
            "" if a is None else "ok" if a >= 99.9 else "warn" if a >= 99 else "bad",
        )
    if module_id == "outages_today":
        n = snap.outages_today
        caption = tr("durée totale {d}").format(d=format_duration(snap.outage_seconds_today)) if n else tr("aucune")
        return View(str(n), caption, "ok" if n == 0 else "warn")
    # last_outage
    if snap.last_outage_start is None:
        return View(tr("Aucune"), tr("depuis le début du suivi"))
    lasted = format_duration(snap.last_outage_seconds)
    if snap.last_outage_ongoing:
        return View(tr("En cours"), tr("depuis {d}").format(d=lasted), "bad")
    return View(ago(snap.last_outage_start, snap.ts), tr("durée {d}").format(d=lasted))
