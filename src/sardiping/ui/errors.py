"""One error dialog for the whole app, written to be copied as is into any ReefKit app (PySide6 only).

Look: a red badge, a short sentence, optional technical details (hidden until asked, copyable) and one OK button.
``show_error`` is the only entry point: blocking by default (like a classic Windows message box), or ``modal=False``
for an error that arrives while the user is doing something else (it never steals a click: it just appears).
Call it from the GUI thread only, with ``app.setStyleSheet(stylesheet())`` applied (see ``theme.py``).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QPaintEvent, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .theme import ASSETS
from .widgets import paint_framed

CORNER = (480, 300)  # a corner of backgrounds/error.png (2000 x 706), in the picture's own pixels
_open: list[QDialog] = []  # non-blocking dialogs: one at a time, and kept alive until closed


class ErrorDialog(QDialog):
    def __init__(self, parent: QWidget | None, app_name: str, title: str, message: str, details: str = ""):
        super().__init__(parent)
        self.setWindowTitle(app_name or QApplication.applicationName())
        self.image = QPixmap(str(ASSETS / "backgrounds" / "error.png"))
        self.setMinimumWidth(380)
        self.setMaximumWidth(560)
        badge = QLabel("!")
        badge.setFixedSize(40, 40)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            "background: #8a1830; color: #ffffff; border: 2px solid #ff6b86; border-radius: 20px;"
            " font-size: 22px; font-weight: 700;"
        )
        heading = QLabel(title)
        heading.setObjectName("title")
        heading.setWordWrap(True)
        body = QLabel(message)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text = QVBoxLayout()
        text.addWidget(heading)
        text.addWidget(body)
        top = QHBoxLayout()
        top.setSpacing(14)
        top.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        top.addLayout(text, 1)

        self.details = QPlainTextEdit(details)
        self.details.setReadOnly(True)
        self.details.setMinimumHeight(120)
        self.details.setVisible(False)
        self.toggle = QPushButton("Détails techniques")
        self.toggle.setObjectName("link")
        self.toggle.setVisible(bool(details))
        self.toggle.clicked.connect(self._toggle)
        self.copy_button = QPushButton("Copier")
        self.copy_button.setVisible(False)
        self.copy_button.clicked.connect(
            lambda: QGuiApplication.clipboard().setText(f"{title}\n{message}\n\n{details}")
        )
        ok = QPushButton("OK")
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addWidget(self.toggle)
        buttons.addStretch(1)
        buttons.addWidget(self.copy_button)
        buttons.addWidget(ok)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 16)  # clear of the picture's frame
        layout.setSpacing(12)
        layout.addLayout(top)
        layout.addWidget(self.details)
        layout.addLayout(buttons)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        super().paintEvent(event)
        paint_framed(self, self.image, CORNER)  # corners (coral, light) keep their shape at any size

    def _toggle(self) -> None:
        shown = not self.details.isVisible()
        self.details.setVisible(shown)
        self.copy_button.setVisible(shown)
        self.toggle.setText("Masquer les détails" if shown else "Détails techniques")
        self.adjustSize()


def show_error(
    parent: QWidget | None,
    message: str,
    *,
    title: str = "Une erreur est survenue",
    details: str = "",
    app_name: str = "",
    modal: bool = True,
) -> None:
    """``app_name`` is the window title; empty means ``QApplication.applicationName()``."""
    # While a modal dialog is open Qt blocks every window outside its hierarchy (clicks only beep): join it.
    dialog = ErrorDialog(QApplication.activeModalWidget() or parent, app_name, title, message, details)
    if modal:
        dialog.exec()
        return
    for old in list(_open):
        old.close()
    _open.append(dialog)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.destroyed.connect(lambda _o=None, d=dialog: _open.remove(d) if d in _open else None)
    dialog.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)  # must not pull a game out of full screen
    dialog.show()
