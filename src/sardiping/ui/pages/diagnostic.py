"""Diagnostic: a short checklist of the path to the Internet, then a probable explanation (never a certainty)."""

from __future__ import annotations

import logging
import threading

from PySide6.QtCore import Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import QComboBox, QProgressBar, QVBoxLayout, QWidget

from ...core.units import format_ms
from ...i18n import tr
from ...services import adapters
from ..actions import trigger
from ..bridge import Bridge
from ..widgets import Panel, button, fill_table, label, row, table

log = logging.getLogger(__name__)
MARK = {"ok": "OK", "warn": "À surveiller", "fail": "Échec", "skipped": "Non testé"}
STATUS = {"Up": "Connecté", "Disconnected": "Déconnecté", "Disabled": "Désactivé"}


class DiagnosticPage(QWidget):
    listed = Signal(list)  # the adapters Windows knows (read off the interface thread)
    repaired = Signal(str, str)  # adapter name, outcome (ok | down | denied | failed)

    def __init__(self, bridge: Bridge) -> None:
        super().__init__()
        self.bridge = bridge
        self.run = button(tr("Lancer le diagnostic"), "primary", slot=lambda: trigger(bridge, "diagnostic", self))
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setVisible(False)
        intro = Panel(tr("Diagnostic de la connexion"))
        intro.add(
            label(
                tr(
                    "Vérifie l'interface, le routeur, Internet par adresse, le DNS, HTTPS, puis la latence, la gigue et les pertes. Il n'utilise presque pas de données."
                ),
                muted=True,
            )
        )
        intro.add(row(self.run, None))
        intro.add(self.bar)
        self.table = table([tr("Vérification"), tr("Résultat"), tr("Détail")])
        self.table.setMinimumHeight(240)
        self.verdict = label(wrap=True)
        self.adapter = label(muted=True)
        result = Panel(tr("Résultat"))
        result.add(self.table)
        result.add(self.verdict)
        result.add(self.adapter)
        self.adapters = QComboBox()
        self.adapters.setAccessibleName(tr("Adaptateur réseau"))
        self.restart = button(
            tr("Redémarrer"), slot=self._repair, tip=tr("Redémarre l'adaptateur, ou le rallume s'il est désactivé")
        )
        self.restart.setAccessibleName(tr("Redémarrer"))  # not the sentence of the tooltip
        self._repairing = False  # a repair waits for Windows: the button stays off even if the page is shown again
        self.repair_note = label(muted=True)
        repair = Panel(tr("Réparer la connexion"))
        repair.add(
            label(
                tr(
                    "Redémarre un adaptateur réseau (carte Ethernet, Wi-Fi), ou le rallume s'il est désactivé, puis attend son retour. Windows demande votre accord d'administrateur à chaque fois ; la connexion est coupée quelques secondes. Si un autre adaptateur reste connecté, vous ne verrez peut-être aucune coupure."
                ),
                muted=True,
            )
        )
        repair.add(row(self.adapters, self.restart))
        repair.add(self.repair_note)
        self.listed.connect(self._on_listed)
        self.repaired.connect(self._on_repaired)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(intro)
        layout.addWidget(result, 1)
        layout.addWidget(repair)
        bridge.snapshot_ready.connect(lambda _s: self.refresh())
        self.refresh()

    # --- adapters: Windows PowerShell never runs on the interface thread -------------------------------------------------
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        self._reload()

    def _reload(self) -> None:
        self._busy(True)
        threading.Thread(target=lambda: self.listed.emit(adapters.list_adapters()), daemon=True).start()

    def _busy(self, on: bool) -> None:
        usable = not on and not self._repairing and self.adapters.count() > 0
        for widget in (self.adapters, self.restart):
            widget.setEnabled(usable)

    def _on_listed(self, found: list) -> None:
        keep = self.adapters.currentData() or self.bridge.snapshot.interface  # else the one in use
        self.adapters.clear()
        for a in found:
            self.adapters.addItem(f"{a.name} · {tr(STATUS.get(a.status, a.status))}", a.name)
        self.adapters.setCurrentIndex(max(0, self.adapters.findData(keep)))
        self._busy(False)
        if not found:
            self.repair_note.setText(tr("Aucun adaptateur n'a pu être lu."))

    def _repair(self) -> None:
        name = self.adapters.currentData()
        if not name:
            return
        self._repairing = True
        self._busy(True)
        self.repair_note.setText(tr("En attente de votre accord Windows…"))
        threading.Thread(target=self._repair_work, args=(name,), daemon=True).start()

    def _repair_work(self, name: str) -> None:
        try:
            outcome = adapters.control([name])
        except Exception:  # whatever happens, the button must come back
            log.exception("repair failed")
            outcome = "failed"
        self.repaired.emit(name, outcome)

    def _on_repaired(self, name: str, outcome: str) -> None:
        self._repairing = False
        self.repair_note.setText(
            {
                "ok": tr("« {n} » a été redémarré : il est de nouveau connecté."),
                "down": tr(
                    "« {n} » a été redémarré, mais il n'a pas retrouvé de liaison : vérifiez le câble ou le Wi-Fi."
                ),
                "denied": tr("Accord Windows refusé : rien n'a été modifié."),
                "timeout": tr(
                    "Windows n'a pas répondu à temps : vérifiez la demande d'autorisation et l'état de « {n} »."
                ),
                "busy": tr("Une autre réparation est déjà en cours."),
            }.get(outcome, tr("Windows n'a pas pu redémarrer « {n} ».")).format(n=name)
        )
        self._reload()  # their state changed

    def refresh(self) -> None:
        runner = self.bridge.runner
        op = runner.active()
        running = op is not None and op.kind == "diagnostic"
        self.bar.setVisible(running)
        self.run.setEnabled(op is None)
        if running and op is not None:
            self.bar.setValue(round(op.fraction * 100))
        report = runner.last_report()
        if report is None:
            self.verdict.setText(tr("Aucun diagnostic pour le moment."))
            return
        fill_table(
            self.table,
            [
                [
                    c.label,
                    tr(MARK[c.status]),
                    " · ".join(
                        p
                        for p in (c.detail, format_ms(c.value) if c.value is not None and c.id != "latency" else "")
                        if p
                    ),
                ]
                for c in report.checks
            ],
        )
        self.verdict.setText(report.verdict)
        a = report.adapter
        self.adapter.setText(
            tr("Interface : {n} · {s} Mb/s{w}").format(
                n=a["name"], s=a["speed_mbps"], w=" · Wi-Fi" if a.get("wifi") else ""
            )
            if a
            else ""
        )
