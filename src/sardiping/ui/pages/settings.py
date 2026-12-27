"""Settings, built from one table of fields: what the measurement does, thresholds, notifications, tests, windows."""

from __future__ import annotations

from dataclasses import fields

from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QLineEdit,
    QListWidget,
    QScrollArea,
    QSpinBox,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ...i18n import tr
from ...models.settings import RANGES, Server, Settings
from ...paths import asset
from ...platform.autostart import Autostart
from ..bridge import Bridge
from ..widgets import Panel, button, label, row

# (attribute, kind, text, hint). kinds: bool | int | float | text | list | ("choice", [(value, text)...])
SECTIONS: tuple[tuple[str, tuple[tuple[str, object, str, str], ...]], ...] = (
    ("Affichage", (
        ("rate_unit", ("choice", [("mbps", "Mb/s (mégabits par seconde)"), ("mo_s", "Mo/s (mégaoctets par seconde)")]), "Unité principale des débits", "Partout dans l'application ; l'autre unité reste donnée entre parenthèses ou en légende (1 Mo/s = 8 Mb/s)."),
    )),
    ("Surveillance", (
        ("interface", "interface", "Interface surveillée", "« auto » suit la route par défaut de Windows."),
        ("latency_interval_s", "float", "Fréquence des sondes de latence (s)", "1 s au minimum : jamais plus vite."),
        ("traffic_interval_s", "float", "Fréquence de lecture du débit (s)", ""),
        ("deep_interval_s", "float", "Vérification approfondie (s)", "Routeur, DNS, HTTPS ; plus souvent en cas d'échecs répétés."),
        ("probe_timeout_ms", "int", "Délai d'attente d'une sonde (ms)", ""),
        ("icmp_targets", "list", "Destinations ping (virgules)", "La première est interrogée ; les autres servent de relais."),
        ("tcp_targets", "list", "Destinations TCP (hôte:port)", "Utilisées si le ping ICMP est filtré."),
        ("dns_name", "text", "Nom testé pour le DNS", ""),
        ("https_url", "text", "Adresse HTTPS testée", ""),
    )),
    ("Seuils d'alerte", (
        ("latency_warn_ms", "int", "Latence élevée à partir de (ms)", ""),
        ("loss_warn_pct", "float", "Pertes à partir de (%)", ""),
        ("jitter_warn_ms", "int", "Gigue élevée à partir de (ms)", ""),
        ("fail_streak", "int", "Échecs consécutifs avant d'agir", "Une sonde isolée ne déclenche jamais d'alerte."),
    )),
    ("Notifications", (
        ("notify_outage", "bool", "Coupure", ""),
        ("notify_reconnect", "bool", "Retour de la connexion", ""),
        ("notify_degraded", "bool", "Dégradation ou ralentissement", ""),
    )),
    ("Historique", (
        ("detail_days", "int", "Conserver le détail minute par minute (jours)", "Au-delà, regroupé par heure."),
        ("history_days", "int", "Conserver événements et statistiques (jours)", ""),
    )),
    ("Tests de débit", (
        ("speedtest_duration_s", "int", "Durée de chaque phase (s)", ""),
        ("streams_down", "int", "Connexions parallèles en descendant", ""),
        ("streams_up", "int", "Connexions parallèles en montant", ""),
        ("download_budget_mb", "int", "Volume maximal par sens (Mo)", "Un test s'arrête à cette limite dans chaque sens ; un téléchargement réel, au total."),
        ("daily_budget_mb", "int", "Volume maximal de tests par jour (Mo)", ""),
    )),
    ("Fenêtre compacte", (
        ("remember_position", "bool", "Mémoriser la position", ""),
        ("compact_show_interface", "bool", "Afficher l'interface réseau", ""),
        ("compact_show_charts", "bool", "Afficher l'évolution en temps réel", ""),
        ("close_to_tray", "bool", "La fermer garde la surveillance active (zone de notification)", ""),
        ("minimize_to_tray", "bool", "La réduire dans la zone de notification", ""),
        ("start_mode", ("choice", [("compact", "Fenêtre compacte"), ("full", "Fenêtre complète")]), "Fenêtre ouverte au démarrage", ""),
    )),
    ("Assistants IA (ReefKit Tools)", (
        ("assistant_api", "bool", "Autoriser les assistants à lire l'état de la connexion", "Désactivé : tout est refusé."),
        ("assistant_tests", "bool", "Autoriser les tests actifs demandés par un assistant", "Ils consomment des données."),
        ("assistant_max_test_mb", "int", "Volume maximal d'un test demandé par un assistant (Mo)", "Jamais au-dessus de votre budget par test."),
    )),
)  # fmt: skip


class LegalDialog(QDialog):
    """Licence of the code, third-party notices and provenance of the graphics, as shipped with the application."""

    FILES = (
        ("legal", "LICENSE.txt"),
        ("legal", "THIRD_PARTY_NOTICES.md"),
        ("legal", "ASSETS.md"),
        ("licenses", "chakra-petch-OFL.txt"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Licences et mentions"))
        self.resize(760, 560)
        view = QTextBrowser()
        parts = [
            f"===== {p[-1]} =====\n\n{asset(*p).read_text(encoding='utf-8')}" for p in self.FILES if asset(*p).is_file()
        ]
        view.setPlainText("\n\n".join(parts) or tr("Fichiers de licence introuvables."))
        layout = QVBoxLayout(self)
        layout.addWidget(view)
        layout.addWidget(button(tr("Fermer"), "action", self.accept))


class SettingsPage(QWidget):
    def __init__(self, bridge: Bridge, autostart: Autostart) -> None:
        super().__init__()
        self.bridge, self.autostart = bridge, autostart
        self.inputs: dict[str, QWidget] = {}
        self.servers: list[Server] = []
        inner = QWidget()
        column = QVBoxLayout(inner)
        column.setContentsMargins(0, 0, 8, 0)
        column.setSpacing(12)
        for title, specs in SECTIONS:
            panel = Panel(tr(title))
            form = QFormLayout()
            form.setSpacing(8)
            for name, kind, text, hint in specs:
                widget = self._input(name, kind)
                self.inputs[name] = widget
                if hint:
                    widget.setToolTip(tr(hint))
                form.addRow(tr(text), widget)
            panel.add(form)
            if title == "Tests de débit":
                panel.add(self._servers_editor())
            column.addWidget(panel)
        system = Panel(tr("Système"))
        self.autostart_box = QCheckBox(tr("Démarrer SardiPing avec Windows (en arrière-plan)"))
        self.illustrations = QCheckBox(tr("Afficher les illustrations de fond"))
        system.add(self.autostart_box)
        system.add(self.illustrations)
        system.add(button(tr("Licences et mentions"), slot=lambda: LegalDialog(self).exec()))
        column.addWidget(system)
        column.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        self.message = label(muted=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll, 1)
        layout.addLayout(
            row(
                button(tr("Enregistrer"), "primary", slot=self.save),
                button(tr("Annuler les modifications"), slot=self.load),
                self.message,
                None,
            )
        )
        self.load()

    # --- widgets -------------------------------------------------------------------------------------------
    def _input(self, name: str, kind: object) -> QWidget:
        if kind == "bool":
            return QCheckBox()
        if kind in ("int", "float"):
            low, high = RANGES.get(name, (0, 1_000_000))
            if kind == "int":
                box: QSpinBox | QDoubleSpinBox = QSpinBox()
            else:
                box = QDoubleSpinBox()
                box.setDecimals(1)
            box.setRange(low, high)  # type: ignore[arg-type]
            return box
        if kind == "interface":
            return QComboBox()  # filled by load() and showEvent(): the adapters change while the application runs
        if isinstance(kind, tuple):
            combo = QComboBox()
            for value, text in kind[1]:
                combo.addItem(tr(text), value)
            return combo
        return QLineEdit()

    def _servers_editor(self) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.addWidget(label(tr("Serveurs de test (protocole LibreSpeed)"), role="section"))
        layout.addWidget(
            label(
                tr(
                    "Sans serveur ajouté ici, SardiPing utilise celui de Cloudflare. Un serveur ajouté est utilisé à sa place, sauf choix contraire dans la page Débit. L'adresse doit être en https:// (http:// n'est accepté que vers cette machine, ou en cochant la case)."
                ),
                muted=True,
            )
        )
        self.server_list = QListWidget()
        self.server_list.setMaximumHeight(110)
        self.server_name, self.server_url = QLineEdit(), QLineEdit()
        self.server_name.setPlaceholderText(tr("Nom"))
        self.server_url.setPlaceholderText("https://…/backend/")
        self.server_http = QCheckBox(tr("http:// autorisé"))
        self.server_message = label(muted=True)
        layout.addWidget(self.server_list)
        layout.addLayout(row(self.server_name, self.server_url, self.server_http))
        layout.addLayout(
            row(
                button(tr("Ajouter"), slot=self._add_server),
                button(tr("Supprimer la sélection"), slot=self._remove_server),
                self.server_message,
                None,
            )
        )
        return box

    def _refresh_servers(self) -> None:
        self.server_list.clear()
        self.server_list.addItems([f"{s.name} — {s.url}" for s in self.servers])

    def _add_server(self) -> None:
        server = Server(
            self.server_name.text().strip()[:60], self.server_url.text().strip(), self.server_http.isChecked()
        )
        if not server.name or not server.valid():
            self.server_message.setText(tr("Nom et adresse https:// valides requis."))
            return
        self.servers = [s for s in self.servers if s.name != server.name] + [server]
        self.server_name.clear()
        self.server_url.clear()
        self.server_message.clear()
        self._refresh_servers()

    def _remove_server(self) -> None:
        row_index = self.server_list.currentRow()
        if row_index >= 0:
            del self.servers[row_index]
            self._refresh_servers()

    # --- load / save ---------------------------------------------------------------------------------------
    def _fill_interfaces(self, combo: QComboBox, keep: str) -> None:
        """The adapters Windows lists now. ``keep`` (the choice) stays in the list, marked unavailable, when it is absent."""
        names = [a.name for a in self.bridge.engine.probes.net.adapters() if a.usable]
        combo.clear()
        combo.addItem(tr("Automatique"), "auto")
        if keep != "auto" and keep not in names:
            combo.addItem(f"{keep} ({tr('indisponible')})", keep)
        for name in names:
            combo.addItem(name, name)
        combo.setCurrentIndex(max(0, combo.findData(keep)))

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        combo = self.inputs["interface"]
        if isinstance(combo, QComboBox):
            self._fill_interfaces(combo, combo.currentData())  # a card plugged in since: choosable now, the choice kept

    def load(self) -> None:
        s = self.bridge.settings
        for name, widget in self.inputs.items():
            value = getattr(s, name)
            if name == "interface" and isinstance(widget, QComboBox):
                self._fill_interfaces(widget, value)
            elif isinstance(widget, QCheckBox):
                widget.setChecked(value)
            elif isinstance(widget, QSpinBox | QDoubleSpinBox):
                widget.setValue(value)
            elif isinstance(widget, QComboBox):
                widget.setCurrentIndex(max(0, widget.findData(value)))
            elif isinstance(widget, QLineEdit):
                widget.setText(", ".join(value) if isinstance(value, list) else str(value))
        self.servers = [Server(x.name, x.url, x.allow_http) for x in s.speedtest_servers]
        self._refresh_servers()
        self.autostart_box.setChecked(self.autostart.is_enabled())
        self.illustrations.setChecked(s.illustrations)
        self.message.clear()

    def save(self) -> None:
        live = self.bridge.settings
        data = live.to_dict()
        for name, widget in self.inputs.items():
            if isinstance(widget, QCheckBox):
                data[name] = widget.isChecked()
            elif isinstance(widget, QSpinBox | QDoubleSpinBox):
                data[name] = widget.value()
            elif isinstance(widget, QComboBox):
                data[name] = widget.currentData()
            elif isinstance(widget, QLineEdit):
                text = widget.text().strip()
                data[name] = (
                    [t.strip() for t in text.split(",") if t.strip()] if isinstance(getattr(live, name), list) else text
                )
        data["speedtest_servers"] = [s.to_dict() for s in self.servers]
        data["illustrations"] = self.illustrations.isChecked()
        clean = Settings.from_dict(data)  # the same checks as on load: a bad value is clamped, never stored
        for f in fields(Settings):
            setattr(live, f.name, getattr(clean, f.name))
        try:
            self.autostart.set_enabled(self.autostart_box.isChecked())
        except OSError:
            self.message.setText(tr("Enregistré, mais le démarrage avec Windows n'a pas pu être modifié."))
        else:
            self.message.setText(tr("Enregistré."))
        self.bridge.save_settings()
        self.load_after_save()

    def load_after_save(self) -> None:
        text = self.message.text()
        self.load()
        self.message.setText(text)  # the clamped values show; the confirmation stays
