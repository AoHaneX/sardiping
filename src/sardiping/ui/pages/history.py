"""History: interruptions, slowdowns, reconnections, speed tests; statistics by period; CSV / JSON export."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import QButtonGroup, QComboBox, QFileDialog, QVBoxLayout, QWidget

from ...core.units import format_bytes, format_datetime, format_duration, format_ms, format_pct, format_rate
from ...i18n import tr
from ..bridge import Bridge
from ..errors import show_error
from ..widgets import Panel, button, fill_table, label, row, table

log = logging.getLogger(__name__)
DAY = 86400
PERIODS = ((1, "Aujourd'hui"), (7, "7 jours"), (30, "30 jours"), (365, "1 an"))
VIEWS = (("events", "Événements"), ("outages", "Coupures"), ("speedtests", "Tests de débit"))
EVENT_NAMES = {
    "outage_start": "Coupure", "outage_end": "Fin de coupure", "reconnect": "Reconnexion", "slowdown": "Ralentissement",
    "dns_issue": "Problème DNS", "interface_down": "Interface déconnectée", "interface_up": "Interface rétablie",
    "speed_drop": "Débit en baisse", "transfer_interrupted": "Transfert interrompu", "monitor_pause": "Pause",
    "monitor_resume": "Reprise", "resume": "Sortie de veille", "monitor_start": "Démarrage", "monitor_stop": "Arrêt",
}  # fmt: skip


class HistoryPage(QWidget):
    def __init__(self, bridge: Bridge) -> None:
        super().__init__()
        self.bridge, self.view = bridge, "events"
        self.period = QComboBox()
        self.period.setAccessibleName(tr("Période"))
        for days, name in PERIODS:
            self.period.addItem(tr(name), days)
        self.period.currentIndexChanged.connect(self.reload)
        self.stats = label(wrap=True)
        head = Panel(tr("Statistiques de la période"))
        head.add(row(label(tr("Période"), muted=True, wrap=False), self.period, None))
        head.add(self.stats)

        self.views = QButtonGroup(self)
        chips = row()
        for key, name in VIEWS:
            chip = button(tr(name), "chip")
            chip.setCheckable(True)
            chip.setChecked(key == self.view)
            chip.setProperty("view", key)
            self.views.addButton(chip)
            chips.addWidget(chip)
        chips.addStretch(1)
        chips.addWidget(button(tr("Exporter en CSV…"), slot=lambda: self._export("csv")))
        chips.addWidget(button(tr("Exporter en JSON…"), slot=lambda: self._export("json")))
        self.views.buttonClicked.connect(lambda chip: self._show(chip.property("view")))
        self.table = table([""])
        self.table.setMinimumHeight(260)
        body = Panel()
        body.add(chips)
        body.add(self.table)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(head)
        layout.addWidget(body, 1)
        bridge.event.connect(lambda _e: self.reload() if self.isVisible() else None)
        self.reload()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        self.reload()

    # --- data ----------------------------------------------------------------------------------------------
    def _bounds(self) -> tuple[float, float]:
        now = self.bridge.engine.clock.wall()
        days = int(self.period.currentData())
        if days == 1:
            from ...core.clock import local_day_start

            return local_day_start(now), now
        return now - days * DAY, now

    def _show(self, view: str) -> None:
        self.view = view
        self.reload()

    def reload(self) -> None:
        store = self.bridge.store
        if store is None:
            self.stats.setText(tr("L'historique n'est pas disponible."))
            return
        since, until = self._bounds()
        s = store.period_stats(since, until)
        self.stats.setText(
            tr(
                "Disponibilité : {a} · coupures : {n} ({d}) · perte moyenne : {l} · latence moyenne : {m} · "
                "débit utilisé moyen : ↓ {rx} ↑ {tx} · tests de débit : {t}. Temps surveillé : {c}."
            ).format(
                a=format_pct(s["availability_pct"], 2),
                n=s["outages"],
                d=format_duration(s["outage_s"]),
                l=format_pct(s["loss_pct"], 2),
                m=format_ms(s["latency_avg_ms"], 1),
                rx=format_rate(s["rx_avg_bps"]),
                tx=format_rate(s["tx_avg_bps"]),
                t=s["speedtests"],
                c=format_duration(s["monitored_s"]),
            )  # fmt: skip
        )
        if self.view == "events":
            self.table.setColumnCount(4)
            self.table.setHorizontalHeaderLabels([tr("Date"), tr("Type"), tr("Résumé"), tr("Détail")])
            rows = [
                [format_datetime(e.ts), tr(EVENT_NAMES.get(e.kind, e.kind)), e.title, e.detail]
                for e in store.events(since, until, limit=1000)
            ]
        elif self.view == "outages":
            self.table.setColumnCount(4)
            self.table.setHorizontalHeaderLabels([tr("Début"), tr("Fin"), tr("Durée"), tr("Cause probable")])
            rows = [
                [
                    format_datetime(o.start),
                    tr("en cours")
                    if o.end is None
                    else format_datetime(o.end) + (" " + tr("(suivi interrompu)") if o.truncated else ""),
                    format_duration(o.duration(until)),
                    o.reason,
                ]
                for o in store.outages(since, until, 1000)
            ]
        else:
            self.table.setColumnCount(7)
            self.table.setHorizontalHeaderLabels(
                [tr("Date"), tr("Test"), tr("Descendant"), tr("Montant"), tr("Latence"), tr("Volume"), tr("Serveur")]
            )
            rows = [
                [
                    format_datetime(r.ts),
                    f"{r.kind} · {r.status}",
                    format_rate(r.down_bps),
                    format_rate(r.up_bps),
                    format_ms(r.ping_ms, 1),
                    format_bytes(r.bytes_down + r.bytes_up),
                    r.server,
                ]
                for r in store.speeds(since, until, limit=1000)
            ]
        fill_table(self.table, rows)

    # --- export --------------------------------------------------------------------------------------------
    def _export(self, fmt: str) -> None:
        store = self.bridge.store
        if store is None:
            return
        name, _ = QFileDialog.getSaveFileName(self, tr("Exporter"), f"sardiping-{self.view}.{fmt}", f"*.{fmt}")
        if not name:
            return
        since, until = self._bounds()
        try:
            Path(name).write_text(store.export(self.view, since, until, fmt), encoding="utf-8", newline="\n")
        except OSError as error:
            log.exception("export failed")
            show_error(self, tr("Le fichier n'a pas pu être écrit."), title=tr("Export impossible"), details=str(error))
