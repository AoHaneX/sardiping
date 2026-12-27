"""The live view of the Applications page: who uses the network this second, once the user accepted the Windows prompt.

A mixin of ``AppsPage`` (apps.py): the methods are the page's own, kept here to keep each file readable. The elevated helper
and its local socket are in ``platform/live_channel.py``.
"""

from __future__ import annotations

import contextlib
import threading
import time

from PySide6.QtCore import Qt

from ...core.units import format_rate
from ...i18n import tr
from ...platform import live_channel
from ...services import appusage
from ...services.appusage import AppUse
from ..widgets import button
from .apps_common import ASKING, LIVE, LIVE_S, RECORD, Host, rates_line

SMOOTH = 3  # seconds averaged in the live view, so that a line does not jump with every second
QUIET = 1000  # bytes per second a program must reach once to join the live list (idle chatter stays out)
IDLE_MS = 60_000  # the live helper stops this long after the live and recording views leave the screen
PROMPT = "Le direct montre, seconde par seconde, ce que chaque programme reçoit et envoie, comme le Gestionnaire des tâches. Windows le réserve aux administrateurs : il vous demandera votre accord à chaque activation, SardiPing ne garde aucun droit ensuite et n'enregistre rien. Le trafic de la machine vers elle-même n'est pas compté."
LIVE_ERRORS = {
    "refused": "La demande a été refusée : le direct n'est pas activé.",
    "denied": "Windows n'a pas accordé les droits administrateur : le direct n'est pas activé.",
    "timeout": "Pas de réponse de Windows : la demande a-t-elle été refusée ou laissée de côté ?",
    "closed": "Le suivi en direct s'est arrêté.",
    "failed": "Le suivi en direct n'a pas pu démarrer sur cette machine.",
    "listen": "SardiPing n'a pas pu ouvrir son canal local pour le direct.",
}


class LiveMixin(Host):
    def _sync_idle(self, shown: bool | None = None) -> None:
        """Keep the elevated helper while it is watched or recording; stop it a minute after nobody needs it."""
        watched = (self.isVisible() if shown is None else shown) and self.minutes in (LIVE, RECORD)
        if self.live_state != "on" or watched or self._helper_recording():
            self._idle.stop()
        else:
            self._idle.start()

    def _start_live(self) -> None:
        self._stop_live()
        server = live_channel.LiveServer(parent=self)
        self.live_server = server
        server.connected.connect(self._on_live_connected)
        server.sample.connect(self._on_sample)
        server.failed.connect(self._on_live_failed)
        self.live_state, self.live_error = "asking", ""
        self._samples.clear()
        self._render()
        if (
            server.listening
        ):  # Windows' consent prompt is answered off this thread: the window must stay alive meanwhile
            threading.Thread(
                target=self._ask_windows, args=(server.name,), name="sardiping-consent", daemon=True
            ).start()
        else:
            self._on_live_failed("listen")

    def _ask_windows(self, name: str) -> None:
        try:
            started = live_channel.start_elevated(name)
        except OSError:
            started = False
        with contextlib.suppress(RuntimeError):  # the page may be gone by the time the user answers
            self.elevated.emit(name, started)

    def _on_elevated(self, name: str, started: bool) -> None:
        server = self.live_server
        if server is None or server.name != name:
            return  # the live view was stopped or restarted while the prompt was open
        if started:
            server.wait()
        else:
            self._on_live_failed("refused")

    def _stop_live(self) -> None:
        server, self.live_server = self.live_server, None
        if server is not None:
            server.stop()  # the helper notices the closed socket within a second and leaves
            server.deleteLater()
        self.live_state = "off"
        self._idle.stop()
        self._samples.clear()
        self._known.clear()
        self._last_active.clear()
        if self.minutes in (LIVE, RECORD):
            self._render()

    def _on_live_connected(self) -> None:
        self.live_state = "on"
        if self.pending_minutes:
            self._begin_recording()
        self._render()

    def _on_live_failed(self, reason: str) -> None:
        self._stop_live()
        self.live_state, self.live_error = "failed", tr(LIVE_ERRORS.get(reason, LIVE_ERRORS["failed"]))
        self.pending_minutes = 0
        if self._helper_recording():
            self._end_recording("interrupted")
        elif self.minutes in (LIVE, RECORD):
            self._render()

    def _on_sample(self, span: float, rows: list) -> None:
        rec = self.recording
        if rec is not None and rec.state == "running":
            rec.add(span, rows)
        self._samples.append((span, {name.lower(): (name, down, up) for name, down, up in rows}))
        if self.minutes in (LIVE, RECORD) and self.isVisible():
            self._render()

    def _connection_counts(self) -> dict[str, int]:
        if time.monotonic() - self._connections_at > LIVE_S:
            self._connections, self._connections_at = appusage.connections_now(), time.monotonic()
        return self._connections

    def _live_uses(self) -> tuple[list[AppUse], list[AppUse]]:
        """``(listed, current)``: every program that ever showed traffic (busiest now first, silent ones last, at 0 %) and
        the ones that move data now. Rates are bytes per second over the last few seconds."""
        seconds = sum(span for span, _ in self._samples) or 1.0
        total: dict[str, AppUse] = {}
        for _span, rows in self._samples:
            for key, (name, down, up) in rows.items():
                use = total.setdefault(key, AppUse(name, ""))
                use.down += down
                use.up += up
        connections = self._connection_counts()
        now = time.monotonic()
        current = {
            key: AppUse(u.name, "", round(u.down / seconds), round(u.up / seconds), connections.get(key, 0))
            for key, u in total.items()
        }
        for key, use in current.items():
            if use.total >= QUIET:  # a program joins the list once it really talks, and then stays
                self._known[key] = use.name
                self._last_active[key] = now
        listed = [
            current.get(key) or AppUse(name, "", 0, 0, connections.get(key, 0)) for key, name in self._known.items()
        ]
        listed.sort(key=lambda u: (u.total, self._last_active.get(u.name.lower(), 0.0)), reverse=True)
        return listed, list(current.values())

    def _render_live(self) -> None:
        if self.live_state != "on":
            asking = self.live_state == "asking"
            self.status.setText("")
            self._message(tr(ASKING) if asking else self.live_error or tr(PROMPT))
            if not asking:
                start = button(tr("Réessayer") if self.live_error else tr("Activer le direct"), "primary")
                start.clicked.connect(self._start_live)
                self.grid.addWidget(start, 1, 0, 1, 5, Qt.AlignmentFlag.AlignLeft)
            return
        if not self._samples:
            self.status.setText("")
            self._message(tr("Droits accordés : en attente des premières mesures…"))
            return
        listed, current = self._live_uses()
        self.status.setText(
            tr("En direct : ↓ {a}  ↑ {b} au total").format(
                a=format_rate(sum(u.down for u in current)), b=format_rate(sum(u.up for u in current))
            )
        )
        if not listed:
            self._message(tr("Aucun trafic réseau en ce moment."))
            return
        # every program counts in the shares, including the ones too quiet to be listed
        self._table(listed, tr("Débit reçu · envoyé"), rates_line, sum(u.total for u in current), limit=None)
