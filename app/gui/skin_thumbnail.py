"""Shared asynchronous skin thumbnails for collection tables and future views."""

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QHeaderView, QTableWidget

from app.services.community_dragon import CommunityDragon, patch_version

THUMBNAIL_SIZE = 48


class _Signals(QObject):
    finished = Signal(str, int, object)


class _ThumbnailWorker(QRunnable):
    def __init__(self, version: str, champion_id: int, skin_ids: list[int], signals: _Signals):
        super().__init__()
        self.version = version
        self.champion_id = champion_id
        self.skin_ids = skin_ids
        self.signals = signals

    def run(self):
        service = CommunityDragon()
        try:
            tiles = service.tiles(self.version, self.champion_id)
            for skin_id in self.skin_ids:
                content = service.thumbnail(self.version, skin_id, tiles.get(skin_id))
                self.signals.finished.emit(self.version, skin_id, content)
        finally:
            service.close()


class SkinThumbnails(QObject):
    """GUI-thread icon cache. Widgets subscribe to changes and ignore stale results."""

    changed = Signal(str, int)

    def __init__(self):
        super().__init__()
        self._icons: dict[tuple[str, int], QIcon] = {}
        self._pending: set[tuple[str, int]] = set()
        self._failed: set[tuple[str, int]] = set()
        self._signals = _Signals(self)
        self._signals.finished.connect(self._finished)
        pixmap = QPixmap(THUMBNAIL_SIZE, THUMBNAIL_SIZE)
        pixmap.fill(QColor("#303946"))
        painter = QPainter(pixmap)
        painter.setPen(QColor("#647184"))
        painter.drawRect(5, 5, THUMBNAIL_SIZE - 11, THUMBNAIL_SIZE - 11)
        painter.end()
        self.placeholder = QIcon(pixmap)

    def icon(self, version: str | None, skin_id: int) -> QIcon:
        return self._icons.get((version, skin_id), self.placeholder)

    def request(self, version: str | None, champion_id: int, skin_ids: list[int]):
        if not version:
            return
        try:
            patch_version(version)
        except ValueError:
            return
        wanted = []
        for skin_id in dict.fromkeys(skin_ids):
            key = (version, skin_id)
            if key not in self._icons and key not in self._pending and key not in self._failed:
                self._pending.add(key)
                wanted.append(skin_id)
        if wanted:
            QThreadPool.globalInstance().start(_ThumbnailWorker(version, champion_id, wanted, self._signals))

    def _finished(self, version: str, skin_id: int, content: bytes | None):
        key = (version, skin_id)
        self._pending.discard(key)
        pixmap = QPixmap()
        if content and pixmap.loadFromData(content):
            pixmap = pixmap.scaled(THUMBNAIL_SIZE, THUMBNAIL_SIZE,
                                   Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
            self._icons[key] = QIcon(pixmap)
            self.changed.emit(version, skin_id)
        else:
            # Retry on the next application launch, without repeatedly requesting failures.
            self._failed.add(key)


_shared: SkinThumbnails | None = None


def skin_thumbnails() -> SkinThumbnails:
    global _shared
    if _shared is None:
        _shared = SkinThumbnails()
    return _shared


def configure_thumbnail_column(table: QTableWidget, column: int):
    table.setIconSize(QSize(THUMBNAIL_SIZE, THUMBNAIL_SIZE))
    table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
    table.setColumnWidth(column, THUMBNAIL_SIZE + 12)


def thumbnail_item(thumbnails: SkinThumbnails, version: str | None, skin_id: int):
    from PySide6.QtWidgets import QTableWidgetItem

    item = QTableWidgetItem()
    item.setIcon(thumbnails.icon(version, skin_id))
    item.setData(Qt.ItemDataRole.UserRole, skin_id)
    return item
