"""Speed tests: quick / full / download / upload tests, the real download test, progress, cancel, last result."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QProgressBar, QVBoxLayout, QWidget

from ...core.units import (
    format_bytes,
    format_datetime,
    format_duration,
    format_ms,
    format_rate,
    format_rate_both,
    format_rate_other,
)
from ...i18n import tr
from ...models.records import SpeedResult
from ..actions import trigger
from ..bridge import Bridge
from ..modules.grid import PHASES
from ..widgets import Panel, StatTile, button, help_button, label, row, set_tone

TESTS = (
    ("quick", "Test rapide", "Latence et débit descendant, 4 s."),
    ("full", "Test complet", "Latence, descendant et montant."),
    ("down", "Descendant seul", ""),
    ("up", "Montant seul", ""),
    ("download", "Téléchargement réel…", "Un téléchargement simple d'un volume choisi, comme un vrai fichier."),
)
STATUS = {"ok": "Terminé", "cancelled": "Annulé", "failed": "Échec"}


TONES = {"ok": "ok", "cancelled": "warn"}  # a failure is "bad"
# What the "?" bubbles say; the mascot speaks.
HELP = {
    "down": (
        "Descendant",
        "Ici, je mesure la vitesse à laquelle les données arrivent chez vous : pages web, vidéos, téléchargements. Plus c'est élevé, mieux c'est. Mb/s : mégabits par seconde (l'unité des abonnements) ; Mo/s : mégaoctets par seconde, environ huit fois moins.",
    ),
    "up": (
        "Montant",
        "La vitesse à laquelle vos données partent vers Internet : envoi de fichiers, visioconférence, sauvegardes en ligne. Elle est souvent plus faible que le descendant, c'est normal. « Non mesuré » : ce test ne l'a pas demandé (le test rapide ne mesure que le descendant).",
    ),
    "peak": (
        "Pic",
        "Le meilleur débit tenu pendant environ une seconde au cours du test. Un pic proche de la moyenne, c'est une ligne régulière ; un grand écart, une ligne qui varie.",
    ),
    "ping": (
        "Latence/Ping",
        "Le temps d'un aller-retour avec le serveur de test, en millisecondes : plus c'est bas, plus tout réagit vite (jeux, appels vidéo). C'est une requête HTTP, pas un ping ICMP : elle donne un chiffre un peu plus élevé que celui du tableau de bord.",
    ),
    "jitter": (
        "Gigue",
        "L'irrégularité de la latence : l'écart moyen entre deux allers-retours successifs. Faible, la connexion est régulière ; élevée, elle abîme les appels vidéo et les jeux, même si le débit est bon.",
    ),
    "volume": (
        "Volume de test",
        "La quantité de données que ce test a réellement fait passer, dans chaque sens. Elle compte dans votre budget du jour, affiché plus bas : à surveiller si votre abonnement est limité.",
    ),
    "server": (
        "Serveur de test",
        "Le serveur qui répond au test. Par défaut, celui de Cloudflare : il voit l'adresse IP du test, comme n'importe quel serveur, mais je ne lui envoie aucun résultat. Vous pouvez ajouter le vôtre dans les paramètres.",
    ),
}
# Which measures a kind of test takes: a tile is shown when it has a value, or when a successful test should have had one.
EXPECTS = {
    "down": ("quick", "full", "down", "download"),
    "up": ("full", "up"),
    "ping": ("quick", "full", "down", "up"),
    "jitter": ("quick", "full", "down", "up"),
}


class ResultView(QWidget):
    """The last result: a status line, one tile per measure, the volume, then warnings and the error if any."""

    def __init__(self) -> None:
        super().__init__()
        self.status, self.meta = label(wrap=False), label(muted=True, wrap=False)
        self.tiles = {
            key: StatTile(tr(name), HELP[key])
            for key, name in (
                ("down", "Descendant"),
                ("up", "Montant"),
                ("peak", "Pic"),
                ("ping", "Latence/Ping"),
                ("jitter", "Gigue"),
            )
        }
        tiles = QHBoxLayout()
        tiles.setContentsMargins(0, 0, 0, 0)
        tiles.setSpacing(8)
        for tile in self.tiles.values():
            tiles.addWidget(tile, 1)
        self.volume = label(muted=True, role="small", wrap=False)
        self.volume_row = QWidget()
        volume = QHBoxLayout(self.volume_row)
        volume.setContentsMargins(0, 0, 0, 0)
        volume.addWidget(self.volume)
        volume.addWidget(help_button(tr(HELP["volume"][0]), tr(HELP["volume"][1])))
        volume.addStretch(1)
        self.warnings, self.error = label(wrap=True), label(wrap=True)
        set_tone(self.warnings, "warn")
        set_tone(self.error, "bad")
        self.tiles_row = QWidget()
        self.tiles_row.setLayout(tiles)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(row(self.status, self.meta, None))
        for part in (self.tiles_row, self.volume_row, self.warnings, self.error):
            layout.addWidget(part)

    def show_result(self, result: SpeedResult | None) -> None:
        if result is None:
            self.status.setText(tr("Aucun test pour le moment."))
            set_tone(self.status, "")
            for part in (self.meta, self.tiles_row, self.volume_row, self.warnings, self.error):
                part.setVisible(False)
            return
        ok = result.status == "ok"
        self.status.setText(tr(STATUS.get(result.status, result.status)))
        set_tone(self.status, TONES.get(result.status, "bad"))
        self.meta.setText(
            " · ".join(x for x in (format_datetime(result.ts), result.server, format_duration(result.duration_s)) if x)
        )
        values = {
            "down": result.down_bps,
            "up": result.up_bps,
            "peak": result.peak_bps or None,
            "ping": result.ping_ms,
            "jitter": result.jitter_ms,
        }
        shown = False
        for key, tile in self.tiles.items():
            value = values[key]
            show = value is not None or (ok and result.kind in EXPECTS.get(key, ()))
            tile.setVisible(show)
            shown = shown or show
            if value is None:
                tile.show_value("—", tr("non mesuré"))
            elif key == "ping":
                tile.show_value(format_ms(value, 1), tr("requête HTTP"))
            elif key == "jitter":
                tile.show_value(format_ms(value, 1), tr("variation de la latence"))
            else:
                tile.show_value(format_rate(value), format_rate_other(value))
        self.tiles_row.setVisible(shown)
        self.volume.setText(
            tr("Volume de test : ↓ {a} · ↑ {b}").format(
                a=format_bytes(result.bytes_down), b=format_bytes(result.bytes_up)
            )
        )
        self.volume_row.setVisible(bool(result.bytes_down or result.bytes_up))
        self.meta.setVisible(True)
        self.warnings.setText("\n".join(f"{tr('Attention')} : {w}" for w in result.warnings))
        self.warnings.setVisible(bool(result.warnings))
        self.error.setText(result.error)
        self.error.setVisible(bool(result.error))


class SpeedPage(QWidget):
    def __init__(self, bridge: Bridge) -> None:
        super().__init__()
        self.bridge = bridge
        self.server = QComboBox()
        self.server.setAccessibleName(tr("Serveur de test"))
        self.server.currentIndexChanged.connect(self._choose_server)
        self.server_note = label(muted=True)
        buttons = row(spacing=8)
        self.buttons: dict[str, object] = {}
        for kind, name, tip in TESTS:
            b = button(
                tr(name), "primary" if kind == "full" else "", slot=lambda k=kind: trigger(bridge, k, self), tip=tr(tip)
            )
            self.buttons[kind] = b
            buttons.addWidget(b)
        buttons.addStretch(1)
        launch = Panel(tr("Lancer un test"))
        launch.add(
            row(
                label(tr("Serveur"), muted=True, wrap=False),
                self.server,
                help_button(tr(HELP["server"][0]), tr(HELP["server"][1])),
                None,
            )
        )
        launch.add(self.server_note)
        launch.add(buttons)
        launch.add(
            label(
                tr(
                    "Ces tests mesurent ce que la ligne peut transporter : ce n'est pas le débit utilisé par votre ordinateur. Ils consomment des données et ne démarrent jamais seuls."
                ),
                muted=True,
            )
        )

        self.phase = label(wrap=False)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.live = label(muted=True)
        self.cancel = button(tr("Annuler le test"), "stop", slot=self._cancel)
        progress = Panel(tr("En cours"))
        progress.add(self.phase)
        progress.add(self.bar)
        progress.add(self.live)
        progress.add(row(self.cancel, None))
        self.progress = progress

        self.result = ResultView()
        self.budget = label(muted=True)
        last = Panel(tr("Dernier résultat"))
        last.add(self.result)
        last.add(self.budget)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        for panel in (launch, progress, last):
            layout.addWidget(panel)
        layout.addStretch(1)
        bridge.snapshot_ready.connect(lambda _s: self.refresh())
        bridge.settings_changed.connect(self._fill_servers)
        self._fill_servers()
        self.refresh()

    def _fill_servers(self) -> None:
        s = self.bridge.settings
        self.server.blockSignals(True)
        self.server.clear()
        for server in s.all_servers():
            self.server.addItem(server.name, server.name)
        chosen = s.chosen_server()
        self.server.setCurrentIndex(self.server.findData(chosen.name))
        self.server.blockSignals(False)
        self.server_note.setText(
            tr(
                "Serveur par défaut. Il voit l'adresse IP du test, comme tout serveur de test ; SardiPing ne lui envoie aucun résultat. Pour utiliser le vôtre : Paramètres → Tests de débit."
            )
            if chosen.provider == "cloudflare"
            else ""
        )
        self.server_note.setVisible(bool(self.server_note.text()))

    def _choose_server(self) -> None:
        self.bridge.settings.speedtest_server = str(self.server.currentData() or "")
        self.bridge.save_settings(apply=False)

    def _cancel(self) -> None:
        self.bridge.runner.cancel()
        self.bridge.poll()

    def refresh(self) -> None:
        runner, s = self.bridge.runner, self.bridge.settings
        op = runner.active()
        self.progress.setVisible(op is not None and op.kind != "diagnostic")
        busy = op is not None
        for b in self.buttons.values():
            b.setEnabled(not busy)  # type: ignore[attr-defined]
        if op is not None and op.kind != "diagnostic":
            pct = round(op.fraction * 100) if op.total_bytes is None else round(op.bytes / op.total_bytes * 100)
            self.phase.setText(f"{tr(PHASES.get(op.phase, 'En cours'))} — {pct} %")
            self.bar.setValue(pct)
            self.live.setText(f"{format_rate_both(op.rate_bps)} · {format_bytes(op.bytes)}")
        shown = self.bridge.operation.result if self.bridge.operation and self.bridge.operation.result else None
        if shown is None and self.bridge.last_results:
            shown = max(self.bridge.last_results.values(), key=lambda r: r.ts)
        self.result.show_result(shown)
        used = runner.used_today()
        self.budget.setText(
            tr("Données de test aujourd'hui : {a} sur {b} (budget quotidien) · par sens : {c} au plus.").format(
                a=format_bytes(used),
                b=format_bytes(s.daily_budget_mb * 1_000_000),
                c=format_bytes(s.download_budget_mb * 1_000_000),
            )
        )
