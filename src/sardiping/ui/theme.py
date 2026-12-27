"""ReefKit look: colours from the shared design tokens, one QSS, the bundled font, the sea background.

Apply once at start: ``load_fonts()`` then ``app.setStyleSheet(stylesheet())`` (the common error dialog reads its colours
from it). The look follows JellyTimer's theme; only the rules this app uses are kept, and there is no animated scene:
a monitor that stays open all day must cost nothing to paint.
"""

from __future__ import annotations

import json
from functools import cache, lru_cache

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from ..i18n import tr
from ..paths import asset, assets_dir

__all__ = [
    "ASSETS",
    "tr",
    "tokens",
    "stylesheet",
    "load_fonts",
    "title_font",
    "style_title",
    "app_icon",
    "paint_window",
]

ASSETS = assets_dir()  # the common error dialog reads its picture from here
FALLBACK = {
    "surface.window": "#00192d", "surface.panel": "rgba(2, 20, 38, 218)", "surface.input": "#102b48",
    "surface.dialog": "#061d30", "text.primary": "#e8edff", "text.secondary": "#acbce4", "text.disabled": "#7b92ad",
    "text.accent": "#21dafa", "border.panel": "#164969", "border.input": "#214967", "border.focus": "#27e0ff",
    "button.default.background": "#0a2a47", "button.default.border": "#215777", "button.hover.background": "#12476a",
    "button.hover.border": "#23caec", "button.primary.start": "#08bfed", "button.primary.end": "#0876ff",
    "button.primary.border": "#19dcff", "button.disabled.background": "#14354d", "button.disabled.border": "#204762",
    "navigation.selected.background": "rgba(6, 63, 102, 220)", "navigation.selected.border": "#13caed",
    "navigation.selected.text": "#27dcff", "navigation.hover.background": "rgba(12, 54, 85, 210)",
    "progress.track": "#112f4e", "progress.fill": "#16c7ea", "selection.list.background": "#114f70",
    "selection.list.text": "#4ce3ff", "selection.input": "#087cac", "scrollbar.handle": "#235b78",
    "tooltip.background": "#08253d", "tooltip.text": "#d8eeff", "tooltip.border": "#2d718b",
}  # fmt: skip
# The tokens define no status colours yet (design-system.md, "unresolved"): local choices shared with the other apps.
SUCCESS, WARNING, DANGER = "#5fe3a1", "#f3a63f", "#ff6b81"
_TITLE = "Consolas"


@lru_cache(maxsize=1)
def _tokens() -> dict[str, str]:
    colors = dict(FALLBACK)
    try:
        raw = json.loads(asset("design", "design-tokens.json").read_text(encoding="utf-8"))["colors"]
        colors.update({k: v["qss"] for k, v in raw.items() if "qss" in v})
    except (OSError, KeyError, ValueError):
        pass  # the bundled copy is checked by the tests; the fallback keeps the UI usable
    return colors


def tokens(name: str) -> str:
    return _tokens().get(name, FALLBACK.get(name, "#ffffff"))


def load_fonts() -> str:
    """Register Chakra Petch (OFL, bundled) and return the title family, Consolas when unavailable."""
    global _TITLE
    font_id = QFontDatabase.addApplicationFont(str(asset("fonts", "chakra-petch-bold.ttf")))
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    _TITLE = families[0] if families else "Consolas"
    return _TITLE


def title_font(pixel_size: int) -> QFont:
    font = QFont(_TITLE)
    font.setPixelSize(pixel_size)
    font.setBold(True)
    return font


def style_title(widget: QWidget, pixel_size: int) -> None:
    """Title look for a label (a widget stylesheet is needed: the application one sets font sizes)."""
    widget.setStyleSheet(f"font-family: '{_TITLE}'; font-size: {pixel_size}px; font-weight: 700;")


@cache
def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 128, 256):
        icon.addFile(str(asset("branding", f"icon-{size}.png")))
    return icon


def stylesheet() -> str:
    t = tokens
    check = str(asset("icons", "check.png")).replace("\\", "/")
    arrow_up = str(asset("icons", "arrow-up.png")).replace("\\", "/")
    arrow_down = str(asset("icons", "arrow-down.png")).replace("\\", "/")
    return f"""
* {{ font-family: "Segoe UI"; font-size: 13px; color: {t("text.primary")}; }}
QWidget#root {{ background: {t("surface.window")}; }}
QDialog, QMessageBox {{ background: {t("surface.dialog")}; }}
QLabel {{ background: transparent; }}
QLabel[muted="true"] {{ color: {t("text.secondary")}; }}
QLabel[role="section"] {{ font-size: 17px; font-weight: 600; }}
QLabel[role="accent"] {{ color: {t("text.accent")}; }}
QLabel[role="stat"] {{ color: {t("text.accent")}; font-size: 22px; font-weight: 600; }}
QLabel[role="small"] {{ color: {t("text.secondary")}; font-size: 11px; }}
QLabel[tone="ok"] {{ color: {SUCCESS}; }}
QLabel[tone="warn"] {{ color: {WARNING}; }}
QLabel[tone="bad"] {{ color: {DANGER}; }}
QFrame#panel {{ background: {t("surface.panel")}; border: 1px solid {t("border.panel")}; border-radius: 15px; }}
QToolButton[role="help"] {{ border-radius: 9px; padding: 0; min-width: 18px; max-width: 18px; min-height: 18px;
  max-height: 18px; font-size: 11px; font-weight: 700; color: {t("text.accent")}; }}
QFrame#tile {{ background: rgba(0, 0, 0, 0.22); border: 1px solid {t("border.panel")}; border-radius: 12px; }}
QFrame#card {{ background: {t("surface.panel")}; border: 1px solid {t("border.panel")}; border-radius: 12px; }}
QFrame#card:hover {{ border-color: {t("button.hover.border")}; }}
QFrame#card[action="true"] {{ border-color: {t("button.default.border")}; }}
QFrame#card[drop="true"] {{ border: 2px dashed {t("border.focus")}; }}
QFrame#card[empty="true"] {{ background: transparent; border: 1px dashed {t("border.input")}; }}
QFrame#card[empty="true"]:hover {{ border: 1px dashed {t("button.hover.border")}; background: {t("navigation.hover.background")}; }}
QFrame#card[empty="true"] QLabel[role="stat"] {{ font-size: 40px; font-weight: 300; color: {t("text.secondary")}; }}
QFrame#card[current="true"] {{ border: 2px solid {t("text.accent")}; }}
QFrame#card:focus {{ border: 2px solid {t("border.focus")}; }}
QFrame#pill {{ background: {t("surface.panel")}; border: 1px solid {t("border.panel")}; border-radius: 11px; }}
QFrame#pill[tone="ok"] {{ border-color: {SUCCESS}; }}
QFrame#pill[tone="warn"] {{ border-color: {WARNING}; }}
QFrame#pill[tone="bad"] {{ border-color: {DANGER}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QPushButton, QToolButton {{ background: {t("button.default.background")}; border: 1px solid {t("button.default.border")};
  border-radius: 9px; padding: 7px 14px; }}
QPushButton:hover, QToolButton:hover {{ background: {t("button.hover.background")}; border-color: {t("button.hover.border")}; }}
QPushButton:focus, QToolButton:focus {{ border: 2px solid {t("border.focus")}; }}
QPushButton:disabled, QToolButton:disabled {{ background: {t("button.disabled.background")};
  border-color: {t("button.disabled.border")}; color: {t("text.disabled")}; }}
QPushButton[role="primary"] {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t("button.primary.start")},
  stop:1 {t("button.primary.end")}); border: 1px solid {t("button.primary.border")}; font-weight: 600; padding: 9px 16px; }}
QPushButton[role="primary"]:disabled {{ color: #e6eef8; }}
QPushButton#primary {{ background: #0676b0; color: #ffffff; border: 1px solid #078bce; font-weight: 600; }}
QPushButton#link {{ background: transparent; border: none; color: {t("text.accent")}; text-align: left; }}
QPushButton[role="stop"] {{ background: #b3263f; border: 1px solid {DANGER}; color: #ffffff; }}
QPushButton[role="stop"]:hover {{ background: #cf2f4b; }}
QWidget#titlebar QToolButton {{ background: transparent; border: 1px solid transparent; padding: 4px; border-radius: 8px; }}
QWidget#titlebar QToolButton:hover {{ background: {t("navigation.hover.background")}; }}
QWidget#titlebar QToolButton:checked {{ background: {t("navigation.selected.background")};
  border-color: {t("navigation.selected.border")}; }}
QWidget#titlebar QToolButton:focus {{ border: 1px solid {t("border.focus")}; }}
QPushButton[role="flat"], QToolButton[role="flat"] {{ background: transparent; border: none; padding: 2px 6px; }}
QPushButton[role="flat"]:hover, QToolButton[role="flat"]:hover {{ background: {t("navigation.hover.background")}; }}
QPushButton[role="nav"] {{ text-align: left; background: transparent; border: 1px solid transparent; border-radius: 12px;
  padding: 10px 12px; font-size: 15px; }}
QPushButton[role="nav"]:hover {{ background: {t("navigation.hover.background")}; }}
QPushButton[role="nav"]:checked {{ background: {t("navigation.selected.background")};
  border: 1px solid {t("navigation.selected.border")}; color: {t("navigation.selected.text")}; }}
/* Qt paints a square box when border-radius is over half the height: 14 px needs a 28 px button (chip), 11 px a 22 px one. */
QPushButton[role="chip"] {{ border-radius: 14px; padding: 5px 14px; }}
QPushButton[role="chipsmall"] {{ border-radius: 11px; padding: 3px 6px; font-size: 11px; }}
QPushButton[role="chip"]:checked, QPushButton[role="chipsmall"]:checked {{ background: {t("navigation.selected.background")};
  border-color: {t("navigation.selected.border")}; color: {t("navigation.selected.text")}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
  background: {t("surface.input")}; border: 1px solid {t("border.input")}; border-radius: 7px; padding: 6px 9px;
  selection-background-color: {t("selection.input")}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{
  border: 1px solid {t("border.focus")}; }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: {t("text.disabled")}; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 24px; min-width: 40px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ subcontrol-origin: border; width: 22px; border: none;
  background: transparent; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; }}
QAbstractSpinBox::up-arrow {{ image: url({arrow_up}); width: 10px; height: 6px; }}
QAbstractSpinBox::down-arrow {{ image: url({arrow_down}); width: 10px; height: 6px; }}
QComboBox {{ min-width: 40px; padding-right: 28px; }}
QComboBox::drop-down {{ width: 26px; border: none; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url({arrow_down}); width: 10px; height: 6px; }}
QComboBox QAbstractItemView, QMenu {{ background: {t("surface.dialog")}; border: 1px solid {t("border.panel")};
  selection-background-color: {t("selection.list.background")}; selection-color: {t("selection.list.text")}; outline: 0; }}
QMenu {{ padding: 4px; }}
QMenu::item {{ padding: 7px 26px 7px 14px; margin: 1px 0; border-radius: 6px; background: transparent; }}
QMenu::item:selected {{ background: #0e4a6e; }}
QMenu::item:disabled {{ color: {t("text.disabled")}; background: transparent; }}
QMenu::separator {{ height: 1px; background: {t("border.panel")}; margin: 4px 8px; }}
QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; background: {t("surface.input")};
  border: 1px solid {t("border.input")}; }}
QCheckBox::indicator:hover {{ border-color: {t("button.hover.border")}; }}
QCheckBox::indicator:checked {{ background: {t("progress.fill")}; border: 1px solid {t("border.focus")};
  image: url({check}); }}
QCheckBox::indicator:disabled {{ background: {t("button.disabled.background")}; border-color: #204762; }}
QCheckBox:focus {{ color: {t("text.accent")}; }}
QListWidget, QTableWidget, QTableView {{ background: rgba(2, 20, 38, 190); border: 1px solid {t("border.panel")};
  border-radius: 8px; gridline-color: {t("border.panel")}; alternate-background-color: rgba(17, 44, 73, 120); outline: 0; }}
QListWidget::item, QTableWidget::item {{ padding: 5px; }}
QListWidget::item:selected, QTableWidget::item:selected {{ background: {t("selection.list.background")};
  color: {t("selection.list.text")}; }}
QHeaderView::section {{ background: {t("surface.dialog")}; color: {t("text.secondary")}; border: none;
  border-bottom: 1px solid {t("border.panel")}; padding: 6px; font-weight: 600; }}
QHeaderView {{ background: transparent; border: none; }}
QTableCornerButton::section {{ background: {t("surface.dialog")}; border: none; }}
QProgressBar {{ background: {t("progress.track")}; border: none; border-radius: 7px; min-height: 13px; max-height: 13px;
  text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {t("progress.fill")}; border-radius: 6px; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t("scrollbar.handle")}; border-radius: 5px; min-height: 28px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t("scrollbar.handle")}; border-radius: 5px; min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolTip {{ background: {t("tooltip.background")}; color: {t("tooltip.text")}; border: 1px solid {t("tooltip.border")};
  padding: 4px 6px; }}
QGroupBox {{ border: 1px solid {t("border.panel")}; border-radius: 10px; margin-top: 12px; padding: 12px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 6px; color: {t("text.secondary")}; }}
"""


@cache
def _backdrop(name: str) -> QPixmap:
    return QPixmap(str(asset("backgrounds", name)))


def backdrop_rect(w: float, h: float, pw: float, ph: float, fit_height: float = 0) -> QRectF:
    """Where the picture (``pw`` x ``ph``) goes in a ``w`` x ``h`` window: covering it, pinned to the top, centred.
    ``fit_height`` scales it for a taller window: the window shows the top of the same picture, whatever its height."""
    scale = max(w / pw, max(h, fit_height) / ph)
    return QRectF((w - pw * scale) / 2, 0, pw * scale, ph * scale)


def paint_window(widget: QWidget, illustrations: bool = True, veil: int = 170, fit_height: float = 0) -> None:
    """Rounded frameless window: the sea picture covered to the window under a night-blue veil that keeps text readable,
    clipped to the rounded corners, then the panel border. Square corners when the window is maximised."""
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    w, h = widget.width(), widget.height()
    radius = 0 if widget.window().isMaximized() else 12
    outline = QPainterPath()
    outline.addRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), radius, radius)
    painter.setClipPath(outline)
    painter.fillRect(0, 0, w, h, QColor(tokens("surface.window")))
    picture = _backdrop("seascape.webp") if illustrations else QPixmap()
    if not picture.isNull():
        target = backdrop_rect(w, h, picture.width(), picture.height(), fit_height)
        painter.drawPixmap(target, picture, QRectF(picture.rect()))
        painter.fillRect(0, 0, w, h, QColor(0, 20, 38, veil))
    painter.setClipping(False)
    painter.setPen(QPen(QColor(tokens("border.panel")), 1))
    painter.drawPath(outline)
