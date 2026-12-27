"""The recording view of the Applications page: choose a duration, follow the progress, read the result."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QButtonGroup, QProgressBar, QSpinBox, QVBoxLayout, QWidget

from ...core.units import format_bytes, format_datetime, format_duration, format_ms, format_pct, format_rate
from ...i18n import tr
from ...services.recording import MAX_MINUTES, MODE_APPS, MODE_TOTAL, Recording
from ..widgets import button, label, row

PRESETS = ((15, "15 min"), (60, "1 h"), (240, "4 h"), (720, "12 h"), (1440, "24 h"))
INTRO = "Mesurez la consommation du réseau pendant la durée de votre choix, de quelques minutes à plusieurs jours. À la fin, SardiPing affiche le volume utilisé, le débit moyen et le ping moyen. Rien n'est envoyé nulle part."
MODES = (
    (MODE_TOTAL, "Total seulement"),
    (MODE_APPS, "Détaillé par programme"),
)
MODE_HINTS = {
    MODE_TOTAL: "Le volume total de la connexion, lu dans le compteur de Windows : aucune autorisation à donner, et l'enregistrement continue même si vous fermez SardiPing (le résultat s'affiche à la réouverture). Windows met son compteur à jour chaque minute : sous 5 minutes, le total est approximatif.",
    MODE_APPS: "Ce que chaque programme reçoit et envoie, seconde par seconde, avec le pic de débit. Windows demande votre accord au démarrage, et SardiPing doit rester ouvert jusqu'à la fin.",
}
STATES = {
    "done": "Terminé",
    "stopped": "Arrêté avant la fin",
    "interrupted": "Interrompu (le suivi en direct s'est arrêté)",
}


def summary_lines(rec: Recording, reference_bps: float | None = None) -> list[str]:
    """What a finished recording says, one line per topic. ``reference_bps``: the last measured download rate, if any."""
    ended = format_datetime(rec.ended) if rec.ended else "—"
    total_only = rec.mode == MODE_TOTAL
    used = (
        tr("Données utilisées : {total} (↓ {down} · ↑ {up}).").format(
            total=format_bytes(rec.down + rec.up), down=format_bytes(rec.down), up=format_bytes(rec.up)
        )
        if rec.volume is not None or not total_only
        else tr("Données utilisées : Windows n'a pas pu donner le total.")
    )
    rates = tr("Débit moyen : ↓ {a} · ↑ {b}").format(a=format_rate(rec.avg_down), b=format_rate(rec.avg_up))
    if not total_only:
        rates += tr(" ; pic : ↓ {c} · ↑ {d}").format(c=format_rate(rec.peak_down), d=format_rate(rec.peak_up))
    lines = [
        tr("{state} : {done} enregistrés sur {planned} prévus (du {start} au {end}).").format(
            state=tr(STATES.get(rec.state, rec.state)),
            done=format_duration(rec.covered_s),
            planned=format_duration(rec.planned_s),
            start=format_datetime(rec.started),
            end=ended,
        ),
        used,
    ]
    if rec.volume is not None or not total_only:  # no figure from Windows: no average to invent either
        lines.append(rates + ".")
    if reference_bps and rec.avg_down:
        pct = rec.avg_down / reference_bps * 100
        lines[-1] += " " + tr("Le descendant moyen représente {p} de votre dernier test de débit ({r}).").format(
            p=format_pct(pct, 0 if pct >= 10 else 1), r=format_rate(reference_bps)
        )
    net = rec.net
    if net.get("latency_avg_ms") is None:
        lines.append(tr("Ping : aucune mesure sur cette période."))
    else:
        lines.append(
            tr("Ping moyen : {a} (maximum {m}) · pertes : {l} · disponibilité : {v} · coupures : {n} ({d}).").format(
                a=format_ms(net["latency_avg_ms"], 1),
                m=format_ms(net.get("latency_max_ms"), 0),
                l=format_pct(net.get("loss_pct"), 2),
                v=format_pct(net.get("availability_pct"), 2),
                n=net.get("outages", 0),
                d=format_duration(net.get("outage_s", 0)),
            )
        )
    if total_only:
        lines.append(tr("Total lu dans le compteur de Windows, sans le détail par programme."))
    return lines


class RecordPanel(QWidget):
    start_requested = Signal(int, str)  # minutes, mode
    stop_requested = Signal()
    reset_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.minutes = QSpinBox()
        self.minutes.setRange(1, MAX_MINUTES)
        self.minutes.setSuffix(" min")
        self.minutes.setValue(60)
        presets = []
        for value, name in PRESETS:
            chip = button(name, "chip", slot=lambda v=value: self.minutes.setValue(v))
            presets.append(chip)
        self.mode = MODE_TOTAL
        self.modes = QButtonGroup(self)
        mode_chips = []
        for key, name in MODES:
            chip = button(tr(name), "chip", slot=lambda k=key: self._set_mode(k))
            chip.setCheckable(True)
            chip.setChecked(key == self.mode)
            self.modes.addButton(chip)
            mode_chips.append(chip)
        self.hint = label(tr(MODE_HINTS[self.mode]), muted=True, role="small")
        self.start = button(
            tr("Démarrer l'enregistrement"),
            "primary",
            slot=lambda: self.start_requested.emit(self.minutes.value(), self.mode),
        )
        self.message = label(muted=True)
        self.idle = QWidget()
        idle = QVBoxLayout(self.idle)
        idle.setContentsMargins(0, 0, 0, 0)
        idle.addWidget(label(tr(INTRO), muted=True))
        idle.addLayout(row(label(tr("Mesure")), *mode_chips, None))
        idle.addWidget(self.hint)
        idle.addLayout(row(label(tr("Durée")), self.minutes, *presets, None))
        idle.addLayout(row(self.start, None))
        idle.addWidget(self.message)

        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.progress_text = label(wrap=False)
        self.so_far = label(muted=True)
        self.stop = button(tr("Arrêter maintenant"), slot=self.stop_requested.emit)
        self.running = QWidget()
        running = QVBoxLayout(self.running)
        running.setContentsMargins(0, 0, 0, 0)
        running.addWidget(self.bar)
        running.addLayout(row(self.progress_text, None, self.stop))
        running.addWidget(self.so_far)

        self.summary = label(wrap=True)
        self.reset = button(tr("Nouvel enregistrement"), "primary", slot=self.reset_requested.emit)
        self.done = QWidget()
        done = QVBoxLayout(self.done)
        done.setContentsMargins(0, 0, 0, 0)
        done.addWidget(self.summary)
        done.addLayout(row(self.reset, None))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for page in (self.idle, self.running, self.done):
            layout.addWidget(page)
        self.show_idle()

    def _set_mode(self, mode: str) -> None:
        self.mode = mode
        self.hint.setText(tr(MODE_HINTS[mode]))

    def _show(self, which: QWidget) -> None:
        for page in (self.idle, self.running, self.done):
            page.setVisible(page is which)

    def show_idle(self, message: str = "", busy: bool = False) -> None:
        self.message.setText(message)
        self.message.setVisible(bool(message))
        self.start.setEnabled(not busy)
        self._show(self.idle)

    def show_running(self, fraction: float, text: str, so_far: str) -> None:
        self.bar.setValue(round(fraction * 1000))
        self.progress_text.setText(text)
        self.so_far.setText(so_far)
        self._show(self.running)

    def show_done(self, lines: list[str]) -> None:
        self.summary.setText("\n".join(lines))
        self._show(self.done)
