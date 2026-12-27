"""What the parts of the Applications page share: its periods, timings, help texts and the way figures are written."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from ...core.units import format_bytes, format_pct, format_rate
from ...i18n import tr
from ...services.appusage import AppUse
from ...services.netvolume import Volume
from ..widgets import StatTile

if TYPE_CHECKING:
    from collections import deque

    from PySide6.QtCore import QTimer, Signal
    from PySide6.QtWidgets import QGridLayout, QLabel, QWidget

    from ...platform import live_channel
    from ...services.recording import Recording
    from ..bridge import Bridge
    from .recording import RecordPanel

LIVE, RECORD = (
    0,
    -1,
)  # the "minutes" of the live view and of the recording view; a period is a positive number of minutes
PERIODS = (
    ("En direct", LIVE),
    ("Enregistrement", RECORD),
    ("24 heures", 1440),
    ("7 jours", 10080),
    ("30 jours", 43200),
)
SHOWN = 20  # the rest of a period is summed in one line
RECORD_SHOWN = 40
LIVE_S, USAGE_S = 5, 300  # connection counts refresh; Windows' counters refresh (they only change about hourly)
TOTALS_S = 120  # the total's own counter moves every minute; reading it costs a PowerShell start
FLUSH_S = 75  # a recording's total is read this long after its end, once Windows' counter has caught up
TOTAL_PERIODS = PERIODS[2:]  # the periods Windows' total is read for
HELP = (
    "Consommation par application",
    "Les périodes (24 heures, 7 jours, 30 jours) viennent du compteur de données de Windows (Paramètres, Réseau, Utilisation des données) : ce que chaque programme a reçu (↓) et envoyé (↑) par votre connexion. Windows ne le met à jour qu'environ toutes les heures : il dit qui a consommé, pas qui consomme à la seconde. La colonne % est la part de chaque programme dans l'ensemble du trafic de la période (ou de l'instant en direct). « En direct » compte les octets de chaque programme à la seconde, comme le Gestionnaire des tâches ; un programme qui est apparu reste dans la liste, à 0 % s'il se tait. « Enregistrement » mesure pendant la durée choisie et résume tout à la fin : le total seul (sans droits, même si SardiPing est fermé) ou le détail par programme (comme le direct). Windows réserve le direct aux administrateurs, donc il demande votre accord à chaque activation.",
)
HELP_TOTAL = (
    "Consommation totale",
    "Tout ce que votre connexion a reçu (↓) et envoyé (↑) sur la période, lu dans le compteur de Windows (Paramètres, Réseau, Utilisation des données) : tous les réseaux utilisés, sans les tunnels VPN (ils compteraient deux fois). Windows le met à jour chaque minute environ, et continue de compter quand SardiPing est fermé. Le réseau local est compris. Aucun droit particulier.",
)
HELP_CONNECTIONS = (
    "Connexions",
    "Le nombre de connexions que l'application garde ouvertes en ce moment, mis à jour toutes les 5 secondes. Beaucoup de connexions ne veut pas dire beaucoup de données : c'est un indice de qui travaille sur le réseau maintenant.",
)
ASKING = "Windows demande votre accord : validez la fenêtre de consentement."


def amounts_line(use: AppUse) -> str:
    return f"↓ {format_bytes(use.down)}   ↑ {format_bytes(use.up)}"


def _rate(bytes_per_s: int) -> str:
    """A rate in the primary unit; ``—`` for nothing and ``< 1 Ko/s`` for a trickle that would read ``0 Ko/s``."""
    if not bytes_per_s:
        return "—"
    text = format_rate(bytes_per_s)
    return "< 1 " + text.split(" ", 1)[1] if text.startswith("0 ") else text


def rates_line(use: AppUse) -> str:
    return f"↓ {_rate(use.down)}   ↑ {_rate(use.up)}"


def share_text(part: float, total: float) -> str:
    """The share of the total as the user reads it: ``13 %``, ``4,6 %``, ``< 1 %``, ``0 %``; ``—`` when nothing was used."""
    if total <= 0:
        return "—"
    if part <= 0:
        return "0 %"
    pct = part / total * 100
    return "< 1 %" if pct < 1 else format_pct(pct, 0 if pct >= 10 else 1)


def show_volume(tile: StatTile, volume: Volume | None) -> None:
    """A period of the total on its tile: the volume large, ↓ and ↑ small; a dash until Windows has answered."""
    if volume is None:
        tile.show_value("—", "", tr("pas encore lu"))
    else:
        tile.show_value(format_bytes(volume.total), f"↓ {format_bytes(volume.down)}   ↑ {format_bytes(volume.up)}")


if TYPE_CHECKING:

    class Host(QWidget):
        """What the live and recording parts expect of the page they are mixed into (AppsPage), for the type checker only."""

        elevated: Signal
        final_ready: Signal
        totals_ready: Signal
        bridge: Bridge
        minutes: int
        status: QLabel
        totals_status: QLabel
        tiles: list[StatTile]
        grid: QGridLayout
        record_panel: RecordPanel
        live_server: live_channel.LiveServer | None
        live_state: str
        live_error: str
        recording: Recording | None
        pending_minutes: int
        totals_at: float
        _totals_busy: bool
        _finishing: bool
        _idle: QTimer
        _record_timer: QTimer
        _samples: deque[tuple[float, dict[str, tuple[str, int, int]]]]
        _known: dict[str, str]
        _last_active: dict[str, float]
        _connections: dict[str, int]
        _connections_at: float

        def _render(self) -> None: ...
        def _message(self, text: str) -> None: ...
        def _table(
            self,
            uses: list[AppUse],
            amounts_title: str,
            amounts_text: Callable[[AppUse], str],
            total: int | None = None,
            limit: int | None = ...,
            connections: bool = True,
        ) -> None: ...
        def _sync_idle(self, shown: bool | None = None) -> None: ...
        def _start_live(self) -> None: ...
        def _helper_recording(self) -> bool: ...
        def _begin_recording(self) -> None: ...
        def _end_recording(self, state: str, at: float | None = None) -> None: ...

else:
    Host = object
