"""Common UI pieces: nine-part frame and error dialog. Needs PySide6 (``pip install -e .[gui]``); runs without a screen."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # no window appears

try:
    from PySide6.QtCore import QEvent, QPoint, Qt, QTimer
    from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QImage, QPainter, QPalette, QPixmap, QRegion
    from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QWidget
except ImportError as error:
    raise unittest.SkipTest("PySide6 absent: pip install -e .[gui]") from error

from sardiping.ui import errors
from sardiping.ui.errors import ErrorDialog, show_error
from sardiping.ui.theme import stylesheet
from sardiping.ui.widgets import paint_framed

app = QApplication.instance() or QApplication([])
app.setStyleSheet(stylesheet())


def flush() -> None:
    """Let Qt finish ``deleteLater`` (closing a non-blocking dialog deletes it)."""
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def watchdog(milliseconds: int = 3000) -> QTimer:
    """Closes any blocking dialog nobody answered, every ``milliseconds``: a broken test fails instead of hanging."""
    timer = QTimer()
    timer.timeout.connect(lambda: (w := QApplication.activeModalWidget()) and w.reject())
    timer.start(milliseconds)
    return timer


def luminance(color: QColor) -> float:
    def channel(value: int) -> float:
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(color.red()) + 0.7152 * channel(color.green()) + 0.0722 * channel(color.blue())


class Frame(QWidget):
    def __init__(self, image: QPixmap, corner: tuple[int, int]):
        super().__init__()
        self.image, self.corner = image, corner

    def paintEvent(self, event) -> None:  # noqa: N802
        paint_framed(self, self.image, self.corner)


class TestPaintFramed(unittest.TestCase):
    # A 100 x 60 picture cut in nine blocks of nine different colors; its corner is 20 x 10.
    COLORS = [
        [QColor(30 * (3 * row + col) + 10, 255 - 25 * (3 * row + col), 40) for col in range(3)] for row in range(3)
    ]

    def setUp(self):
        picture = QPixmap(100, 60)
        painter = QPainter(picture)
        xs, ys = [0, 20, 80, 100], [0, 10, 50, 60]
        for row in range(3):
            for col in range(3):
                painter.fillRect(xs[col], ys[row], xs[col + 1] - xs[col], ys[row + 1] - ys[row], self.COLORS[row][col])
        painter.end()
        self.frame = Frame(picture, (20, 10))

    def rgb(self, width: int, height: int):
        self.frame.resize(width, height)
        image = QImage(width, height, QImage.Format.Format_RGB32)
        self.frame.render(image)
        return lambda x, y: QColor(image.pixel(int(x), int(y))).getRgb()[:3]

    def assert_color(self, at, x: float, y: float, row: int, col: int) -> None:
        self.assertEqual(at(x, y), self.COLORS[row][col].getRgb()[:3], f"pixel ({x}, {y}) should be block {row},{col}")

    def test_corners_keep_their_proportions_while_the_middle_stretches(self):
        for width, height in [(200, 120), (600, 200)]:
            at = self.rgb(width, height)
            cw, ch = 20 * width / 100, 10 * width / 100  # the corner follows the width, both ways: its shape is kept
            for row, y in enumerate([ch / 2, height / 2, height - ch / 2]):
                for col, x in enumerate([cw / 2, width / 2, width - cw / 2]):
                    self.assert_color(at, x, y, row, col)
            # The corner ends exactly where it should (2 px either side of its edge), top-left and bottom-right.
            self.assert_color(at, cw - 2, ch - 2, 0, 0)
            self.assert_color(at, cw + 2, ch - 2, 0, 1)
            self.assert_color(at, cw - 2, ch + 2, 1, 0)
            self.assert_color(at, width - cw + 2, height - ch + 2, 2, 2)
            self.assert_color(at, width - cw - 2, height - ch + 2, 2, 1)
            self.assert_color(at, width - cw + 2, height - ch - 2, 1, 2)

    def test_a_short_window_never_makes_corners_overlap(self):
        at = self.rgb(400, 60)  # the corner would be 40 px tall: it is cut to half the window (30 px)
        for (x, y), (row, col) in {
            (1, 1): (0, 0), (398, 1): (0, 2), (1, 58): (2, 0), (398, 58): (2, 2), (200, 5): (0, 1), (200, 55): (2, 1),
            (1, 27): (0, 0), (398, 27): (0, 2), (1, 33): (2, 0), (398, 33): (2, 2),  # either side of the 30 px seam
        }.items():  # fmt: skip
            self.assert_color(at, x, y, row, col)


class TestErrorDialog(unittest.TestCase):
    def tearDown(self):
        for dialog in list(errors._open):
            dialog.close()
        flush()
        self.assertEqual(errors._open, [])

    def test_text_stays_readable_on_the_picture(self):
        long_message = "Un message assez long pour passer à la ligne " * 4
        cases = [
            ("Titre court", "Impossible d'enregistrer le fichier.", "", False),
            ("Une erreur est survenue", long_message, "Traceback...\n" * 12, True),
            ("Un titre vraiment très long qui doit passer à la ligne dans la boîte d'erreur", "Court.", "x", True),
        ]
        for title, message, details, expanded in cases:
            dialog = ErrorDialog(None, "Test", title, message, details)
            self.assertFalse(dialog.image.isNull(), "backgrounds/error.png did not load")
            if expanded:
                dialog.toggle.click()
            dialog.show()
            app.processEvents()
            background = QImage(dialog.size(), QImage.Format.Format_RGB32)  # the picture alone, without the widgets
            dialog.render(background, QPoint(), QRegion(), QWidget.RenderFlag.DrawWindowBackground)
            for label in dialog.findChildren(QLabel):
                if label.text() == "!":
                    continue
                self.assertGreaterEqual(
                    label.height() + 1, label.heightForWidth(label.width()), f"{label.text()!r} cut"
                )
                flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft)
                area = QFontMetrics(label.font()).boundingRect(label.contentsRect(), flags, label.text())
                area.translate(label.mapTo(dialog, QPoint(0, 0)))
                brightest = max(
                    luminance(QColor(background.pixel(x, y)))
                    for x in range(area.left(), area.right() + 1)
                    for y in range(area.top(), area.bottom() + 1)
                )
                ink = label.palette().color(QPalette.ColorRole.WindowText)  # what the stylesheet really gives it
                contrast = (luminance(ink) + 0.05) / (brightest + 0.05)
                self.assertGreaterEqual(contrast, 4.5, f"{label.text()[:30]!r} is hard to read ({contrast:.1f}:1)")
            dialog.close()

    def test_technical_details_unfold_and_copy(self):
        dialog = ErrorDialog(None, "Test", "Titre", "Message", "détail 1\ndétail 2")
        dialog.show()
        self.assertTrue(dialog.toggle.isVisible())
        self.assertFalse(dialog.details.isVisible() or dialog.copy_button.isVisible())
        dialog.toggle.click()
        self.assertTrue(dialog.details.isVisible() and dialog.copy_button.isVisible())
        self.assertTrue(dialog.details.isReadOnly())  # selectable by hand, never editable
        self.assertEqual(dialog.toggle.text(), "Masquer les détails")
        dialog.copy_button.click()
        self.assertEqual(QGuiApplication.clipboard().text(), "Titre\nMessage\n\ndétail 1\ndétail 2")
        dialog.toggle.click()
        self.assertFalse(dialog.details.isVisible() or dialog.copy_button.isVisible())
        plain = ErrorDialog(None, "Test", "Titre", "Message")  # nothing technical to show: no button for it
        plain.show()
        self.assertFalse(plain.toggle.isVisible())
        dialog.close()
        plain.close()

    def test_a_blocking_error_waits_for_ok(self):
        seen = []

        def press_ok() -> None:
            dialog = QApplication.activeModalWidget()  # it is the active modal window while it waits
            seen.append((dialog, dialog.isModal()))
            dialog.findChild(QPushButton, "primary").click()  # the OK button

        QTimer.singleShot(50, press_ok)
        guard = watchdog()
        show_error(None, "Message", title="Titre")  # returns only once the dialog is answered
        guard.stop()
        self.assertEqual(len(seen), 1)
        self.assertIsInstance(seen[0][0], ErrorDialog)
        self.assertTrue(seen[0][1])
        self.assertEqual(seen[0][0].result(), QDialog.DialogCode.Accepted)  # OK answered it, not the watchdog

    def test_non_blocking_errors_return_at_once_and_replace_each_other(self):
        guard = watchdog(1000)  # a call that blocks is closed here, and the checks below then fail
        show_error(None, "Un", modal=False)
        self.assertEqual(len(errors._open), 1)
        first = errors._open[0]
        self.assertTrue(first.isVisible())
        self.assertFalse(first.isModal())  # the user keeps working in the other windows
        show_error(None, "Deux", modal=False)
        guard.stop()
        flush()
        self.assertEqual(len(errors._open), 1)  # one at a time, the old one is gone
        self.assertTrue(errors._open[0].isVisible())
        errors._open[0].close()
        flush()
        self.assertEqual(errors._open, [])

    def test_a_non_blocking_error_joins_the_modal_window_already_open(self):
        outer, seen = QDialog(), []

        def raise_error() -> None:
            show_error(None, "Arrivée pendant une fenêtre modale", modal=False)
            seen.append(errors._open[0])
            outer.accept()

        QTimer.singleShot(50, raise_error)
        guard = watchdog()
        outer.exec()
        guard.stop()
        self.assertEqual(len(seen), 1)
        self.assertIs(seen[0].parent(), outer)  # otherwise Qt blocks it: clicks only beep


if __name__ == "__main__":
    unittest.main()
