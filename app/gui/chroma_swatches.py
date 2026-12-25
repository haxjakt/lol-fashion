"""Reusable, display-only chroma circles and asynchronous metadata loading."""

from PySide6.QtCore import QObject, QPointF, QRunnable, QRect, QRectF, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPolygonF
from PySide6.QtWidgets import (
    QGridLayout, QLabel, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QToolTip,
    QVBoxLayout, QWidget,
)

from app.models.chromas import ChromaColor
from app.services.community_dragon import CommunityDragon, patch_version

DIAMETER = 18
GAP = 4
FALLBACK = "#697482"


def paint_swatch(painter: QPainter, rect: QRectF, chroma: ChromaColor):
    """Paint the same solid or diagonally divided circle in every view."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = QPainterPath()
    shape.addEllipse(rect)
    painter.setClipPath(shape)
    colors = chroma.colors or (FALLBACK,)
    painter.fillRect(rect, QColor(colors[0]))
    if len(colors) > 1:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors[1]))
        painter.drawPolygon(QPolygonF([
            rect.topRight(), rect.bottomRight(), rect.bottomLeft(),
        ]))
    painter.restore()
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QColor("#8290a1"))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(rect.adjusted(0.5, 0.5, -0.5, -0.5))
    painter.restore()


class ChromaCircle(QWidget):
    def __init__(self, chroma: ChromaColor, parent=None):
        super().__init__(parent)
        self.chroma = chroma
        self.setFixedSize(DIAMETER, DIAMETER)
        self.setToolTip(chroma.name or f"Chroma {chroma.id}")
        self.setAccessibleName(self.toolTip())

    def paintEvent(self, event):
        painter = QPainter(self)
        paint_swatch(painter, QRectF(self.rect()), self.chroma)
        painter.end()


class ChromaSwatches(QWidget):
    """Full list of circles, suitable for a scroll area or detail panel."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(GAP)
        self.set_chromas(())

    def set_chromas(self, chromas):
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
                item.widget().hide()
        if not chromas:
            self.grid.addWidget(QLabel("—"), 0, 0)
            return
        for index, chroma in enumerate(chromas):
            self.grid.addWidget(ChromaCircle(chroma), index // 12, index % 12)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignLeft)


def swatch_layout(rect: QRect, count: int):
    """Reserve room for the skin name and show an overflow indicator if needed."""
    if not count:
        return [], None, rect.right()
    available = min(6 * (DIAMETER + GAP), max(0, int(rect.width() * 0.5) - 8))
    slots = max(0, available // (DIAMETER + GAP))
    if not slots:
        return [], None, rect.right()
    visible = min(count, slots if count <= slots else max(0, slots - 1))
    overflow = count - visible
    width = visible * (DIAMETER + GAP) + (DIAMETER + GAP if overflow else 0)
    x = rect.right() - width + 1
    y = rect.center().y() - DIAMETER // 2
    circles = [QRect(x + i * (DIAMETER + GAP), y, DIAMETER, DIAMETER) for i in range(visible)]
    more = QRect(x + visible * (DIAMETER + GAP), y, DIAMETER + GAP, DIAMETER) if overflow else None
    return circles, more, x - GAP


class SkinNameDelegate(QStyledItemDelegate):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.chromas = {}

    def set_chromas(self, chromas):
        self.chromas = chromas
        if self.parent():
            self.parent().viewport().update()

    def paint(self, painter, option, index):
        colors = self.chromas.get(index.data(Qt.ItemDataRole.UserRole), ())
        circles, more, right = swatch_layout(option.rect.adjusted(4, 0, -4, 0), len(colors))
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        if circles or more:
            width = max(0, right - opt.rect.left() - 6)
            opt.text = opt.fontMetrics.elidedText(opt.text, Qt.TextElideMode.ElideRight, width)
        style = opt.widget.style() if opt.widget else self.parent().style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        for rect, chroma in zip(circles, colors):
            paint_swatch(painter, QRectF(rect), chroma)
        if more:
            painter.save()
            painter.drawText(more.adjusted(-2, 0, 2, 0), Qt.AlignmentFlag.AlignCenter,
                             f"+{len(colors) - len(circles)}")
            painter.restore()

    def helpEvent(self, event, view, option, index):
        colors = self.chromas.get(index.data(Qt.ItemDataRole.UserRole), ())
        circles, more, _ = swatch_layout(option.rect.adjusted(4, 0, -4, 0), len(colors))
        for rect, chroma in zip(circles, colors):
            if rect.contains(event.pos()):
                QToolTip.showText(event.globalPos(), chroma.name or f"Chroma {chroma.id}", view)
                return True
        if more and more.contains(event.pos()):
            QToolTip.showText(event.globalPos(), "Open the skin to see all chromas", view)
            return True
        return super().helpEvent(event, view, option, index)


class _ChromaSignals(QObject):
    finished = Signal(str, int, object)


class _ChromaWorker(QRunnable):
    def __init__(self, version, champion_id, signals):
        super().__init__()
        self.version = version
        self.champion_id = champion_id
        self.signals = signals

    def run(self):
        service = CommunityDragon()
        try:
            result = service.chromas(self.version, self.champion_id)
            self.signals.finished.emit(self.version, self.champion_id, result)
        finally:
            service.close()


class ChromaMetadata(QObject):
    ready = Signal(str, int, object)

    def __init__(self):
        super().__init__()
        self.cache = {}
        self.pending = set()
        self.signals = _ChromaSignals(self)
        self.signals.finished.connect(self._finished)

    def request(self, version, champion_id):
        if not version:
            return
        try:
            patch_version(version)
        except ValueError:
            return
        key = (version, champion_id)
        if key not in self.cache and key not in self.pending:
            self.pending.add(key)
            QThreadPool.globalInstance().start(_ChromaWorker(version, champion_id, self.signals))

    def get(self, version, champion_id):
        return self.cache.get((version, champion_id), {})

    def _finished(self, version, champion_id, result):
        key = (version, champion_id)
        self.pending.discard(key)
        self.cache[key] = result
        self.ready.emit(version, champion_id, result)


_shared = None


def chroma_metadata():
    global _shared
    if _shared is None:
        _shared = ChromaMetadata()
    return _shared
