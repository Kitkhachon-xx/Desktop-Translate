"""Region selector and the click-through overlay that draws Thai text over each OCR line."""
import ctypes
import sys

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

from dt_contract.models import Box, ScreenResponse

MIN_PX = 8
MAX_PX = 40
FAMILIES = ["Leelawadee UI", "Tahoma"]
WDA_EXCLUDEFROMCAPTURE = 0x11  # Windows 10 2004+


def exclude_from_capture(widget: QWidget) -> None:
    """Screen grabs skip this window, so the overlay never ends up in the image sent to OCR."""
    if sys.platform == "win32":
        ctypes.windll.user32.SetWindowDisplayAffinity(int(widget.winId()), WDA_EXCLUDEFROMCAPTURE)


def to_logical(box: Box, dpr: float) -> QRect:
    """Server boxes are physical pixels of the grabbed region; the overlay draws in logical ones."""
    return QRect(round(box.x / dpr), round(box.y / dpr), round(box.w / dpr), round(box.h / dpr))


def fit_font(text: str, rect: QRect) -> QFont:
    """Largest pixel size (MIN_PX..MAX_PX) at which word-wrapped text fits inside rect."""
    font = QFont()
    font.setFamilies(FAMILIES)
    for px in range(min(MAX_PX, max(rect.height(), MIN_PX)), MIN_PX, -1):
        font.setPixelSize(px)
        br = QFontMetrics(font).boundingRect(rect, Qt.TextWordWrap, text)
        if br.width() <= rect.width() and br.height() <= rect.height():
            return font
    font.setPixelSize(MIN_PX)
    return font


class Overlay(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        exclude_from_capture(self)
        self.items: list[tuple[QRect, str]] = []

    def show_result(self, region: QRect, dpr: float, resp: ScreenResponse) -> None:
        self.items = [(to_logical(l.box, dpr), t) for l, t in zip(resp.lines, resp.translations)]
        self.setGeometry(region)
        self.show()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        for rect, text in self.items:
            p.fillRect(rect, QColor(255, 255, 255))
            p.setPen(QColor(20, 20, 20))
            p.setFont(fit_font(text, rect))
            p.drawText(rect, Qt.AlignCenter | Qt.TextWordWrap, text)


class RegionSelector(QWidget):
    """Fullscreen dim layer over the virtual desktop; drag a rectangle, Esc cancels."""

    selected = Signal(QRect)  # global logical coordinates

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setCursor(Qt.CrossCursor)
        self.start = self.end = QPoint()

    def open(self) -> None:
        if sys.platform == "win32":
            ctypes.windll.user32.ClipCursor(None)  # games confine the cursor to their window; free it to drag
        self.start = self.end = QPoint()
        self.setGeometry(QGuiApplication.primaryScreen().virtualGeometry())
        self.show()
        self.activateWindow()
        self.raise_()

    def mousePressEvent(self, e):
        self.start = self.end = e.position().toPoint()

    def mouseMoveEvent(self, e):
        self.end = e.position().toPoint()
        self.update()

    def mouseReleaseEvent(self, e):
        rect = QRect(self.start, e.position().toPoint()).normalized()
        self.hide()
        if rect.width() > 4 and rect.height() > 4:
            self.selected.emit(rect.translated(self.geometry().topLeft()))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 100))
        sel = QRect(self.start, self.end).normalized()
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillRect(sel, Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.setPen(QColor(0, 170, 255))
        p.drawRect(sel)
